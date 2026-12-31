import {createBakedRecovery, clearBakedCrash, stoppedMessage} from './baked_recovery.js';
import { createPieceOwnerKey } from './piece_owner.js';
import { pieceRenderMeshIndex } from './piece_host_reseat.js';
import { floorPiece } from './kitchen_runs.js';
import { copyPieceHostChecks } from './piece_host_checks.js';
import { yardFireplace, yardFireplaceFrame, yardFireplaceOutline } from './yard_fireplaces.js';
import { kitchenStats } from './kitchen_cost.js';
import { createRunDrag } from './run_drag.js';
import { cloneMaterial } from './material_clone.js';
import { handPlantHit } from './hand_plant_scene.js';
import { bedPlantRefId, pickBedPlantAt, findBedPlant } from './bed_plants.js';
import { bedPlantBase } from './bed_plant_scene.js';
import { plantMixMap } from './plant_mixes.js';
import { plantSpeciesMap } from './plant_species.js';
import { BED_SLAB_TOP_FT } from './yard_surface_constants.js';
import { withDraft } from './draft_mode.js';
import { editorBakeText, fingerprintScene, diffFingerprints, renderRecord, planText } from './scene_parity.js';
import { gutterPlacement, GUTTER_SITE_FIELDS } from './gutters.js';
import { planHasGutters } from './gutter_presence.js';
import { porchStairs, stairSide } from './porch_stairs.js';
import { porchDoors } from './porch_doors.js';
import { porchFireplaces } from './porch_fireplaces.js';
import { porchPosts, postRef } from './porch_posts.js';
import { createSelectionFocus } from './selection_focus.js';
import { roomFloor, openingFloor } from './twin_floors.js';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { mountEditorCamera } from './editor/camera_controls.js';
import { RectAreaLightUniformsLib } from 'three/addons/lights/RectAreaLightUniformsLib.js';
import { buildTwin, buildingKey, buildOpeningPatch, buildStructurePatch, FT, PICK_LAYER, polygon, stairFloorGeometry, mergeStatic, contains, stairHoles, allPorches, boxGeometry } from './twin_generator.js';
import { installOpeningPatch } from './opening_patch.js';
import { structurePatch, groundStructureScope, structurePreview, unionStructureScopes, installPatchCover, structureGuttersCovered, structurePorchesCovered } from './structure_patch.js';
import { unseatedLamps, yardLampsMoved, equal as samePlacing } from './lamp_records.js';
import { span as editSpan } from './edit_timing.js';
import { heightAt } from './twin_roof.js';
import { groundAt, groundSamples, buildingGround, buildingBase } from './twin_ground.js';
import { buildYard, yardKey, yardMaterialKey, yardPartKeys } from './twin_yard.js';
import { applyYardLook } from './yard_look.js';
import { applyWaterLook } from './effects/water_surface.js';
import { base, disposeObject, manifest, materialSlot, kitMaterial, currentMaterial, applyMaterialParams, copyMaterialParams, alphaModeOf, scaleStyledFadeAlpha, cachedModelRecord } from './twin_library.js';
import { hostedLampTransform, itemScale } from './model_anchors.js';
import { watchMaterialCatalogue } from './material_watch.js';
import { watchPlantSpecies } from './plant_watch.js';
import { watchPlantMixes } from './plant_mix_watch.js';
import { watchTwinPlan } from './plan_watch.js';
import { grassLawn } from './yard_grass.js';
import { QUALITY_CHOICES, QUALITY_STORAGE, TIERS, pickTier, livePlantCardsFor, rendererName, viewerQuality } from './twin_tiers.js';
import { hostPoint } from './twin_hosts.js';
import { siteRecord, siteShapeKinds, sitePoints, sourceMaterialOf, expandKeepMaterials } from './objects.js';
import { selectionBoxes, selectionBoxFor, projectSelectionBoxes } from './editor/selection_bounds.js';
import { keepLive } from './live/live.js';
import { mountGlance } from './live/glance.js';
import { mountIdle } from './live/idle.js';
import { mountGlanceSettings } from './live/glance_settings.js';
import { mountEnergySettings } from './live/energy_settings.js';
import { mountBake } from './bake/runtime.js';
import { isModelLightMaterial } from './bake/model_light_material.js';
import { registerBakeSource, captureBakeMaterials, bakeAuthoredMaterial, BAKE_SOURCE_TIER } from './bake/source.js';
import { withoutSurfaceMaterials } from './bake/geometry_key.js';
import { atlasMesh } from './bake/atlas.js';
import { sunPosition, moonPosition, moonIllumination, localSiderealTime } from './sky/ephemeris.js';
import { lookAt, modelDirection, previewDate, resolveSite, readNightBrightness, writeNightBrightness, clampNightBrightness } from './sky/look.js';
import { createSky, sampleSkyIrradiance, transmittance, fogColour } from './sky/atmosphere.js';
import { createEnvironmentLight, carryEnvironmentCorrection, environmentCorrection, correctionChanged, applyEnvironmentCorrection } from './sky/environment_light.js';
import { createCloudPass } from './sky/cloud_pass.js';
import { createWeatherClock, sourceEntity, neutralWeather, createWeatherPreview, mountWeatherState, weatherHaze, weatherExtinction, weatherLightingKey, sunAirVisibility, sunDiscVisibility } from './sky/weather.js';
import { installPlantWind } from './sky/wind.js';
import { installStageHaze, startEnvironmentFrame } from './sky/stage_haze.js';
import { installCloudShadow } from './sky/cloud_shadow.js';
import { installWeatherSurface } from './sky/weather_surface.js';
import { INDOOR_ENV_SHARE, INDOOR_ENV_MATERIALS } from './sky/indoor_environment.js';
import { createRoofWater, eaveRunoff } from './sky/roof_water.js';
import { seasonState, createSeasonPreview, installSeasons } from './sky/seasons.js';
import { createPrecipitation } from './sky/precipitation.js';
import { createEaveStreams } from './sky/eave_streams.js';
import { createSkyCover, writeWeatherOpen, writeWeatherOpenSliced, refreshSlabCover } from './sky/sky_cover.js';
import { createSeasonTouches } from './sky/season_touches.js';
import { mountTimeScrub, mountNightBrightness } from './sky/time_scrub.js';
import { defaultStage, mountStageSettings } from './stage_settings.js';
import { mountNeighbourhood } from './neighbourhood/view.js';
import { createNeighbourhoodSwitch } from './neighbourhood/switch.js';
import { mountNeighbourhoodControl } from './neighbourhood/control.js';
import { mountNeighbourhoodDrawer } from './neighbourhood/drawer.js';
import { autoReadStyle } from './neighbourhood/style_read.js';
import { mountWeatherSettings } from './weather_settings.js';
import { mountSound } from './sound/mount.js';
import { weatherState as pickWeather } from './sky/overcast.js';
import { createUnlit } from './unlit.js';
import { createModeMaterials, shouldSkipModeObject } from './view_mode_materials.js';
import { EDITOR_LAYER, GIZMO_LAYER, VIEW_MODES, markEditorOverlay } from './view_modes.js';
import { createViewing, transparentSort } from './viewing.js';
import { createLevels } from './levels.js';
import { mountFrameMeter } from './frame_meter.js';
import { mountGridDebug } from './bake/grid_debug.js';
import { createPost, EMITTER_GAIN } from './post.js';
import { createReflectionProbes } from './reflection_probes.js';
import { programReady, programsReady, submittedPrograms, waitForLinks } from './program_links.js';
import { batchFor, createProgramQueue, ProgramPriority } from './program_queue.js';
import { prepareEnergyCopy } from './live/energy.js';
import { bakeLoadingStatus, createBakeExpectation } from './live/viewer_lighting.js';
import { createPieceVisibility } from './twin_visibility.js';
import { freezeViewerMatrices } from './static_matrices.js';
import { buildEffects, effectsKey } from './effects/index.js';
import { fixtureModelsKey } from './fixture_models.js';
import { readLookStore, resolveLooks } from './look_set.js';

// A recut owns both host walls, including the wall an opening just left.
function changedOpeningWalls(before, after, levelId = null) {
  const walls = new Set(), oldOpenings = new Map((before.openings || []).map(o => [o.id, o]));
  for (const opening of after.openings || []) {
    const old = oldOpenings.get(opening.id);
    if (!old || ['wall', 'at', 'width', 'sill', 'head'].every(k => old[k] === opening[k])) continue;
    for (const id of [old.wall, opening.wall])
      if (after.walls.some(w => w.id === id && (levelId === null || w.level === levelId))) walls.add(id);
  }
  return walls;
}
// Gable holes span wall geometry and roof-owned fill. Identify both the
// roof section(s) and any aligned gable-end walls so live drags recut both.
const gableOpenings = building => (building.openings || []).filter(o => o.section || o.gable)
  .map(renderRecord).sort((a, b) => String(a.id).localeCompare(String(b.id)));
function changedGableOpenings(before, after) {
  const sections = new Set(), walls = new Set(), openings = new Set();
  const oldOpenings = new Map((before.openings || []).map(o => [o.id, o]));
  const addWallHits = (b, o) => {
    const section = b.roof?.sections?.find(s => s.id === o.section);
    if (!section?.rect?.length) return;
    const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis;
    const end = section.rect[axis + (o.gable === 'front' ? 0 : 2)];
    for (const w of b.walls || []) if (w.kind !== 'separator'
      && Math.abs(w.from[axis] - end) <= (w.thickness || .5) + .6
      && Math.abs(w.to[axis] - end) <= (w.thickness || .5) + .6
      && Math.max(w.from[other], w.to[other]) > section.rect[other] - .6
      && Math.min(w.from[other], w.to[other]) < section.rect[other + 2] + .6) walls.add(w.id);
  };
  for (const opening of after.openings || []) {
    if (!(opening.section || opening.gable)) continue;
    const old = oldOpenings.get(opening.id);
    if (!old || ['section', 'gable', 'x', 'y', 'at', 'width', 'sill', 'head'].every(k => old[k] === opening[k])) continue;
    openings.add(opening.id);
    for (const [b, o] of [[before, old], [after, opening]]) if (o?.section) {
      if (b.roof?.sections?.some(s => s.id === o.section)) sections.add(o.section);
      addWallHits(b, o);
    }
  }
  return { sections, walls, openings };
}
function openingPatchHasGhost(before, after, walls, gableSections = null, gableIds = null) {
  return [before, after].some(b =>
    b.walls.some(w => walls.has(w.id) && w.state === 'ghost')
    || (b.openings || []).some(o => (walls.has(o.wall) || gableSections?.has(o.section) || gableIds?.has(o.id)) && o.state === 'ghost')
    || (b.roof?.sections || []).some(s => gableSections?.has(s.id) && s.state === 'ghost')
    || (b.anchors || []).some(a => walls.has(a.host?.wall) && a.state === 'ghost'));
}

export async function mountTwin(el, { plan, kit, tier, preserveCamera = false, round = null, lighting = null, bake = true, bakedLightExpected = false, site = {}, stage = null, liveUpdates = true, requiredPlants, viewer = false, bakedSource = false, qualityStorage, bakedStatus, standalone = false, houseOnly = false } = {}) {
  kit = kit || {};
  kit.manifest ||= manifest(kit);
  // Owner decision 2026-11-21 supersedes B15: the editor bakes on request;
  // the viewer only draws stored lighting. Both use the neutral bake source.
  const editor = !!el.closest?.('.editor-shell');
  const pieceVisibility = createPieceVisibility({levelRoot: () => twin?.groups.roof});
  let runDrag=null;
  const bakes = bake !== false;
  const search = new URLSearchParams(location.search);
  const choice = viewer && !editor ? viewerQuality(search, qualityStorage) : search.get('tier');
  const recovery = createBakedRecovery({enabled:viewer && !editor, choice,
    standalone, status:bakedStatus});
  const probe = document.createElement('canvas').getContext('webgl2');
  if (!probe) {
    if (recovery.refused()) return {graphicsRefused:true};
    throw new Error('This screen needs WebGL 2 to show the house.');
  }
  let wantsBaked = viewer && !editor && choice === 'baked' && !recovery.blocked;
  const bakedHouse = wantsBaked || bakedSource;
  tier = bakedHouse || (choice === 'baked' && recovery.blocked) ? 'low' : choice && choice !== 'baked' ? choice : tier;
  if (!Object.hasOwn(TIERS, tier)) tier = pickTier(search, probe);
  const livePlantCards = livePlantCardsFor(search, probe);
  let reportedTier = wantsBaked ? 'baked' : tier;
  probe.getExtension('WEBGL_lose_context')?.loseContext();
  const settings = TIERS[tier];
  let renderer3;
  try { renderer3 = new THREE.WebGLRenderer({ antialias: bakedHouse || settings.antialias }); }
  catch (error) { if (recovery.refused()) return {graphicsRefused:true}; throw error; }
  let panelBlocks = null;
  if (viewer && !editor && !recovery.panelStopped && search.get('paneltest') === '1') {
    try {
      const {createBlockRecorder} = await import('./panel_blocks.js');
      panelBlocks = createBlockRecorder(renderer3.getContext());
    } catch { /* Diagnostics must never prevent the viewer or test from loading. */ }
  }
  let bakedViewer = null;
  if (wantsBaked) bakedStatus?.('Loading baked lighting…');
  recovery.announce();
  let awaitingCrashRestore = false;
  const contextLost = event => {
    if (!wantsBaked) return;
    event.preventDefault();
    awaitingCrashRestore = true;
    ++environmentEpoch;
    recovery.lost({baked:true, panel:!!view.panelTest,
      save:() => view.panelTest?.saved,
      release() {
        wantsBaked = false; reportedTier = view.tier = 'low';
        bakedViewer?.dispose(); bakedViewer = null;
        environmentLight?.dispose();
        el.dispatchEvent(new CustomEvent('twintierchange'));
      }});
  };
  const contextRestored = () => { if (awaitingCrashRestore) { awaitingCrashRestore = false; updateTime(false, true); syncLowLighting(); render(); } };
  renderer3.domElement.addEventListener('webglcontextlost', contextLost);
  renderer3.domElement.addEventListener('webglcontextrestored', contextRestored);
  renderer3.setPixelRatio(settings.pixelRatio);
  renderer3.shadowMap.enabled = settings.shadows;
  renderer3.shadowMap.type = THREE.PCFShadowMap;
  renderer3.toneMapping = THREE.ACESFilmicToneMapping;
  renderer3.info.autoReset = false;
  renderer3.localClippingEnabled = !editor;
  renderer3.setTransparentSort?.(transparentSort);
  el.appendChild(renderer3.domElement);
  const scene = new THREE.Scene(), perspective = new THREE.PerspectiveCamera(38, 1, 0.1, 1000);
  const orthographic = new THREE.OrthographicCamera(-10, 10, 10, -10, 0.1, 1000);
  let camera = perspective;
  perspective.layers.enable(EDITOR_LAYER); orthographic.layers.enable(EDITOR_LAYER);
  const clouds = createCloudPass(renderer3, {tier});
  const post = settings.occlusion ? createPost(renderer3, scene, camera, {samples: settings.antialias ? 4 : 0, clouds, tier, warmOrtho: editor}) : null;
  clouds.warm(post?.target);
  // three keys every program on where it draws. With the composer on, the
  // picture draws into its half-float target (linear, no tone mapping), so a
  // warm-up compiled for the canvas warmed programs nothing draws, and the real
  // ones compiled on the main thread at first draw: seconds of frozen page each
  // time the light set or the bake changed on a full house. Every warm-up
  // compiles for where the picture draws. While one is in flight, render()
  // keeps the last picture (HOLD_MS at most): a frame drawn with a program
  // still compiling waits for the GPU on the main thread.
  const compileFor = renderer3.compileAsync?.bind(renderer3), HOLD_MS = 15000;
  const programQueue = !editor && !kit.bakeOnly && renderer3.createProgramWarmup ? createProgramQueue({
    rendererBusy: () => renderer3.info.programs?.some(program => !programReady(program)),
    // Nothing is on screen to keep smooth before the first picture.
    batchSize: priority => firstPictureReady ? batchFor(priority) : Infinity,
  }) : null;
  if (programQueue) renderer3.stableShadowProgramLights = true;
  let firstPictureReady = !programQueue;
  let firstHiddenLook = null;
  let shaderLook = new AbortController();
  let drawnFrames = 0;
  const frameWaits = new Set();
  const linearTarget = {};
  function queuePrograms(root, options = {}) {
    const {renderTarget, targetScene = scene, include, materials, environmentMaps, signal, priority, eligible,
      passes = false} = options;
    const destination = renderTarget !== undefined ? renderTarget
      : (!state.unlit && state.viewMode !== 'wireframe' && post?.target) || null;
    const work = renderer3.createProgramWarmup(root, camera, targetScene || root, {
      destination, linearTarget, include, materials, environmentMaps, shadows: passes,
      castsShadow: viewing?.castsShadow,
      background: passes && root === scene && !materials ? new Set([scene.background, sky.cube]) : null,
      normal: passes && destination === post?.target ? post?.normalWarmup : null,
      prepare(object, material) {
        const previous = object.material;
        const single = {traverse: visit => visit(object)};
        try {
          if (materials?.has(object)) prepareEnergyCopy(previous, material);
          object.material = material;
          stageHaze.prepare(single); cloudShadow.prepare(single); plantWind.prepare(single);
          seasons.prepare(single); weatherSurface.prepare(single);
        } finally { object.material = previous; }
      },
    });
    return programQueue.submit(work, {signal, priority, eligible});
  }
  async function warmViewerObjects(root, options = {}) {
    while (!disposed && !options.signal?.aborted) {
      const look = shaderLook.signal;
      const signal = options.signal ? AbortSignal.any([look, options.signal]) : look;
      const ready = await queuePrograms(root, {...options, passes:true, signal});
      if (!look.aborted) return ready;
    }
    return false;
  }
  // What a time or weather look can change in every material's program key.
  function programLook() {
    const lights = [];
    scene.traverseVisible(o => {
      if (o.isLight) lights.push(o.type + (o.castShadow ? 'S' : '') + (o.map ? 'M' : ''));
    });
    return [lights.sort().join(), renderer3.toneMapping, renderer3.shadowMap.enabled, scene.fog?.isFogExp2, !!scene.fog,
      scene.environment?.uuid, scene.background?.isTexture ? scene.background.mapping : 'colour',
      state.unlit, state.viewMode].join('|');
  }
  function shaderLookChanged() {
    shaderLook.abort(); shaderLook = new AbortController();
  }
  let compiling = 0, holdSince = 0;
  let linking = 0;
  const compileBehind = (target, eye, targetScene = null, { renderTarget, include, allLinks = false, signal } = {}) => {
    const saved = [renderer3.getRenderTarget(), renderer3.getActiveCubeFace(), renderer3.getActiveMipmapLevel()];
    const omitted = [];
    try {
      stageHaze.prepare(target);
      cloudShadow.prepare(target);
      plantWind.prepare(target);
      seasons.prepare(target);
      weatherSurface.prepare(target);
      const destination = renderTarget !== undefined ? renderTarget
        : (!state.unlit && state.viewMode !== 'wireframe' && post?.target) || null;
      // Never undefined: three reads the target's fields when it is not null.
      renderer3.setRenderTarget(destination);
      if (allLinks && renderer3.compile) {
        // r187 compiles hidden meshes too. Leave the scene's real lights,
        // fog and environment in place, and omit only the receiver materials.
        if (include) target.traverse(object => {
          if (object.material && !include(object)) { omitted.push([object, object.material]); object.material = null; }
        });
        const materials = renderer3.compile(target, eye, targetScene);
        const programs = submittedPrograms(renderer3, materials);
        linking++;
        return waitForLinks(() => programsReady(renderer3, programs), () => disposed || signal?.aborted)
          .finally(() => { linking--; });
      }
      return compileFor(target, eye, targetScene);
    } finally {
      for (const [object, material] of omitted) object.material = material;
      renderer3.setRenderTarget(...saved);
    }
  };
  function holdShaderPicture(ready) {
    if (!compiling++) holdSince = performance.now();
    return ready.finally(() => { if (!--compiling && !disposed) render(); });
  }
  if (compileFor) renderer3.compileAsync = (target, eye, targetScene = null) =>
    holdShaderPicture(compileBehind(target, eye, targetScene));
  const controls = new OrbitControls(camera, renderer3.domElement);
  controls.maxPolarAngle = Math.PI * 0.49;
  controls.enableDamping = false;
  let perspectivePose = null, lastOrtho = 'top', perspectiveControls = null;
  const poseOf = () => ({ camera, position: camera.position.clone(), quaternion: camera.quaternion.clone(),
    up: camera.up.clone(), target: controls.target.clone(), zoom: camera.zoom,
    top: camera.top, bottom: camera.bottom, left: camera.left, right: camera.right,
    near: camera.near, far: camera.far, name: state.camera,
    controlState: { minPolarAngle: controls.minPolarAngle, maxPolarAngle: controls.maxPolarAngle, zoomToCursor: controls.zoomToCursor } });
  function useCamera(next, namedOrtho = false) {
    if (camera.isPerspectiveCamera && next.isOrthographicCamera) perspectiveControls = {
      minPolarAngle: controls.minPolarAngle, maxPolarAngle: controls.maxPolarAngle, zoomToCursor: controls.zoomToCursor,
    };
    const wasOrtho = camera.isOrthographicCamera;
    camera = next; view.camera = camera; controls.object = camera;
    controls.enableRotate = !camera.isOrthographicCamera;
    if (namedOrtho) {
      controls.minPolarAngle = 0; controls.maxPolarAngle = Math.PI; controls.zoomToCursor = true;
    } else if ((wasOrtho || camera.isOrthographicCamera) && perspectiveControls) Object.assign(controls, perspectiveControls);
    // r187 OrbitControls caches the camera-up basis in its constructor. The
    // shared Top camera has a different up vector, so refresh that basis too.
    controls._quat?.setFromUnitVectors(camera.up, new THREE.Vector3(0, 1, 0));
    controls._quatInverse?.copy(controls._quat).invert();
  }
  function restorePose(saved) {
    saved.camera.up.copy(saved.up || new THREE.Vector3(0, 1, 0));
    useCamera(saved.camera, saved.name?.startsWith('ortho-'));
    if (saved.controlState) Object.assign(controls, saved.controlState);
    camera.position.copy(saved.position); controls.target.copy(saved.target);
    for (const key of ['zoom', 'top', 'bottom', 'left', 'right', 'near', 'far']) if (saved[key] !== undefined) camera[key] = saved[key];
    state.camera = saved.name; controls.update(); camera.quaternion.copy(saved.quaternion);
    camera.updateProjectionMatrix(); camera.updateMatrixWorld(true);
  }
  if (!THREE.UniformsLib.LTC_FLOAT_1) RectAreaLightUniformsLib.init();
  const SUN_INTENSITY = 3.0;
  const sun = new THREE.DirectionalLight('#fff0d4', SUN_INTENSITY);
  const moon = new THREE.DirectionalLight('#99b8ff', 0);
  sun.name = 'real-sun'; moon.name = 'real-moon';
  // Both lights remain in the program set. Only the sun casts a shadow.
  moon.castShadow = false;
  sun.castShadow = settings.shadows;
  sun.shadow.autoUpdate = false;
  if (settings.shadows) {
    sun.shadow.mapSize.set(4096, 4096);
    sun.shadow.bias = -0.0002; sun.shadow.normalBias = 0.025;
  }
  const ambient = new THREE.HemisphereLight('#d9e9ff', '#68764f', 1.8);
  scene.add(sun, sun.target, moon, moon.target, ambient);
  let yardGroup = null;
  let neighbourhood = null, neighbourhoodReady = false;
  let neighbourhoodSwitch = null;
  const sky = createSky(renderer3, {tier, clouds}), environment = sky.environment;
  const environmentLight = wantsBaked ? createEnvironmentLight(renderer3) : null;
  let environmentEpoch = 0, environmentMeasurements = 0, bakedCpu = null, environmentCpu = null;
  let bakedWeather = null, lightAnchor = null;
  let skyCorrection = {top:[1,1,1], bottom:[1,1,1]};
  const stageHaze = installStageHaze(scene, sky);
  const cloudShadow = installCloudShadow(scene, clouds);
  const plantWind = installPlantWind(scene,{tier});
  const weatherSurface = installWeatherSurface(scene);
  const roofWater = createRoofWater();
  const seasons = installSeasons(scene);
  const precipitation = createPrecipitation(scene,{tier});
  const eaves = createEaveStreams(scene,{tier}),runoff={};
  const eaveLamps=()=>view.live?.lights?.()||[];
  post?.setWetGround({weatherSurface:weatherSurface.uniforms.weatherSurface,...precipitation.uniforms});
  const seasonTouches = createSeasonTouches(scene,{tier});
  let precipitationPlan=null,precipitationRoofs=null,precipitationCover=null;
  let eavePlan=null,eaveRoofs=null,eaveGutters=null;
  let cloudCentre=[0,0];
  let stageOverride = stage?.radius_override === undefined ? stage?.radius ?? null : stage.radius_override;
  const stageForPlan = (nextPlan,data=neighbourhood?.data,ready=neighbourhoodReady) => {
    return {...defaultStage(nextPlan, ready ? data : null, stageOverride), neighbourhood:ready};
  };
  function syncStage(nextPlan) {
    const value = stageForPlan(nextPlan);
    cloudCentre=value.centre.map(v => v*FT);
    stageHaze.set({centre:value.centre.map(v => v*FT), radius:value.radius*FT});
    cloudShadow.set({centre:value.centre.map(v => v*FT), radius:value.radius*FT});
    precipitation.setStage({centre:value.centre.map(v => v*FT), radius:value.radius*FT});
    seasonTouches.setStage({centre:value.centre.map(v => v*FT), radius:value.radius*FT});
    // A pending mount already uses stageFor(data). An old deferred yard must
    // not replace that build with the off-stage radius before it attaches.
    if(neighbourhoodReady || !neighbourhoodSwitch?.busy)neighbourhood?.setStage(
      !neighbourhoodReady && neighbourhood?.data?.status==='ready'
        ? stageForPlan(nextPlan,neighbourhood.data,true) : value, {plan:nextPlan});
  }
  syncStage(plan);
  scene.add(sky.object);
  let twin = null, disposed = false, revision = 0, bakeSignature = null;
  let plantsPending = bakes && !requiredPlants, plantDeadline, bakeWaiting = false, bakeStarts = 0;
  let drawingHeld = false;
  const drawPlantCards = () => !drawingHeld;
  let roomFireplacePreviewPlan = null, roomFireplacePreviewWork = null;
  let generatedPorches = new Map(), generatedColumns = new Map();
  const pendingPostCover = new Set();
  const pendingItemPlans = new Map();
  // The plan a failed rebuild left on screen. Its lamps wait for the next explicit settle or gesture.
  let heldSeats = null;
  // The plan the yard was last built for, or is being built for.
  let yardPlan = null;
  // The yard build under way: what it was started for.
  let yardBuilding = null;
  // The plan the scene last settled, rebuilt or took over. `plan` is also written by previews and their cancel.
  let acceptedPlan = plan;
  // A model that arrives under a gesture or over a preview would be placed off the accepted plan, and the end of the
  // gesture would not carry it back. It waits until the scene is at that plan again. A viewer previews nothing.
  // A failed rebuild leaves a plan nothing will settle by itself: the model then waits, without a timer, for the
  // next plan that is drawn or accepted.
  const heldModels = [];
  let heldTimer = null;
  function installHeldModels() {
    clearTimeout(heldTimer); heldTimer = null;
    if (!heldModels.length) return;
    if (!disposed && (view.isGestureActive?.() || planText(plan) !== planText(acceptedPlan))) {
      if (view.isGestureActive?.() || plan !== heldSeats && view.hasPendingPreview()) wakeHeldModels();
      return;
    }
    for (const install of heldModels.splice(0)) install(); // One whose item was replaced, deleted or closed drops its model.
    bakedViewer?.modelsChanged();
    if (!disposed) { sun.shadow.needsUpdate = true; render(); }
  }
  function wakeHeldModels() {
    if (heldModels.length) heldTimer ??= setTimeout(installHeldModels, 50);
    if (lateOpenings.size) lateOpeningTimer ??= setTimeout(installLateOpenings, 200);
  }
  const holdModel = install => { heldModels.push(install); installHeldModels(); };
  const lateOpenings = new Map();
  let lateOpeningTimer = null, lateOpeningWork = null, settling = 0;
  let lateOpeningAbort = null;
  const lateOpeningFailures = new WeakMap();
  const lateOpeningFirstArrival = new WeakMap();
  const lateOpeningBusy = () => rebuildWork || settling || !view.ready || view.yardSettling || view.houseSettling
    || view.exposureSettling || openingJobs.size || exposureJobs.size || parityWork;
  function queueLateOpenings(id, model) {
    if (disposed || model.root.userData.disposed) return;
    if (![...model.pendingOpenings.values()].some(p => p.arrived)) return;
    lateOpenings.set(id, model);
    if (!lateOpeningFirstArrival.has(model)) lateOpeningFirstArrival.set(model, Date.now());
    clearTimeout(lateOpeningTimer);
    const remaining = 20000 - (Date.now() - lateOpeningFirstArrival.get(model));
    lateOpeningTimer = setTimeout(installLateOpenings, editor ? 200 : Math.max(0, Math.min(200, remaining)));
  }
  async function installLateOpenings() {
    lateOpeningTimer = null;
    if (disposed) { lateOpenings.clear(); return; }
    if (lateOpeningWork || lateOpeningBusy()) {
      if (lateOpenings.size) lateOpeningTimer = setTimeout(installLateOpenings, 100);
      return;
    }
    if (view.isGestureActive?.() || planText(plan) !== planText(acceptedPlan)) {
      if (view.isGestureActive?.() || plan !== heldSeats && view.hasPendingPreview())
        lateOpeningTimer = setTimeout(installLateOpenings, 100);
      return;
    }
    let selected, wait=200;
    for(const [id,model] of lateOpenings){
      const building=plan.buildings.find(b=>b.id===id);
      for(const pending of model.pendingOpenings.values())
        if(!building?.openings?.some(o=>o.id===pending.id && o.model===pending.asset))pending.cancel();
      const wanted=twin?.buildings.get(id)?.model===model && !model.root.userData.disposed &&
        [...model.pendingOpenings.values()].some(p=>p.arrived);
      const loading=[...model.pendingOpenings.values()].some(p=>!p.arrived && !p.failed && !p.cancelled && !p.controller?.signal.aborted && !p.recordWatching);
      const remaining=20000-(Date.now()-(lateOpeningFirstArrival.get(model)??Date.now()));
      if(!wanted || editor || !loading || remaining<=0){selected={id,model,wanted};break;}
      wait=Math.min(wait,remaining);
    }
    if(!selected){if(lateOpenings.size)lateOpeningTimer=setTimeout(installLateOpenings,wait);return;}
    const {id,model,wanted}=selected;
    lateOpenings.delete(id);
    if (!wanted) lateOpeningFirstArrival.delete(model);
    if (wanted) {
      // Recheck at the mutation boundary: no deferred yard, exposure, opening or
      // editor acceptance may lose its revision to this optional model.
      if (lateOpeningBusy()) { lateOpenings.set(id, model); wakeHeldModels(); return; }
      model.stale = true;
      try {
        const shown = plan;
        lateOpeningAbort = new AbortController();
        lateOpeningWork = view.rebuild(shown, {preserveYard: true, waitSignal: lateOpeningAbort.signal, previewCurrent: () =>
          !settling && !view.isGestureActive?.() && plan === shown && planText(plan) === planText(acceptedPlan)});
        const result = await lateOpeningWork;
        if (result?.adopted) { lateOpeningFirstArrival.delete(model); bakedViewer?.modelsChanged(); }
        else if (!disposed && twin?.buildings.get(id)?.model === model) lateOpenings.set(id, model);
      } catch (error) {
        console.error('Late opening rebuild failed', error);
        const failures = (lateOpeningFailures.get(model) || 0) + 1;
        lateOpeningFailures.set(model, failures);
        if (!disposed && twin?.buildings.get(id)?.model === model) {
          if (failures <= 2) {
            lateOpenings.set(id, model);
            clearTimeout(lateOpeningTimer);
            lateOpeningTimer = setTimeout(installLateOpenings, failures * 500);
          } else {
            lateOpeningFirstArrival.delete(model);
            for (const pending of [...model.pendingOpenings.values()]) if (pending.arrived) pending.cancel();
            model.pendingOpenings.changed?.();
          }
        }
      }
      finally { lateOpeningWork = null; lateOpeningAbort = null; }
    }
    if (lateOpenings.size) lateOpeningTimer ??= setTimeout(installLateOpenings, 200);
  }
  const lampsOf = id => twin?.buildings.get(id)?.model.lamps;
  const pendingStructurePlans = new Map();
  const pendingStructureScopes = new Map();
  // Eligibility and settle inspect the same immutable preview pair. Resolve
  // the roof/porch read closure once; never feed its expanded owners back as
  // topology debt on the next comparison.
  const resolvedStructureScopes = new Map();
  function resolveStructureScope(before, after, pending) {
    const cached = resolvedStructureScopes.get(after.id), unseated = unseatedLamps(lampsOf(after.id), after), seats = [...unseated || []].join();
    if (cached?.before === before && cached.after === after && cached.pending === pending && cached.seats === seats) return cached.scope;
    const scope = structurePatch(before, after, pending, unseated);
    resolvedStructureScopes.set(after.id, {before, after, pending, seats, scope});
    return scope;
  }
  const exposureJobs = new Set();
  let pendingHouseExposure = null;
  let pendingYardExposure = null;
  let yardTask = 0;
  const openingJobs = new Set(), openingVersions = new Map(), pendingOpeningWalls = new Map(), pendingGableSections = new Map();
  const ghostOpeningPreviews = new Set(), ghostOpeningJobs = new Map();
  const porchGeometry = building => {
    const porches=allPorches(building),ids=new Set(porches.map(p=>p.id));
    return JSON.stringify([
      (building.rooms || []).filter(r=>r.kind==='porch' && ids.has(r.id)).map(r=>[r.id,r.polygon]),
      porches.map(p=>[p.id,p.polygon]),
    ]);
  };
  let rebuildWork = null, parityWork = null;
  const usesLooks = !editor && tier === 'low' && !kit.bakeOnly;
  let lookStore = null, lookPlan = null, lookRead = null;
  let lookReadIncomplete = false, lookListFailed = false, lookRefreshPending = false;
  const lookKit = () => ({...kit, plantMixes:plantMixMap(), plantSpecies:plantSpeciesMap()});
  function requestLooks(nextPlan, {refresh = false, retry = false} = {}) {
    if (!usesLooks || !nextPlan || disposed) return Promise.resolve();
    lookRead?.abort();
    lookRead = new AbortController();
    const signal = kit.bakeSignal ? AbortSignal.any([lookRead.signal, kit.bakeSignal]) : lookRead.signal;
    lookPlan = nextPlan;
    lookRefreshPending ||= refresh;
    retry &&= !lookRefreshPending;
    const ready = readLookStore(nextPlan, lookKit(), {signal,refresh:lookRefreshPending,
      retry,readList:!retry || lookListFailed || !lookStore,previous:lookStore}).then(async store => {
      if (signal.aborted) return;
      lookListFailed = !store;
      lookReadIncomplete = !store || store.incomplete;
      if (!store) return;
      lookRefreshPending = false;
      lookStore = store;
      if (twin) await updateDisplayedLooks();
    }).catch(error => {
      if (!signal.aborted) lookReadIncomplete = true;
      console.warn('Model look refresh failed:', error);
    });
    if (kit.bakeModels) return ready;
    // The file list and record reads can finish after the first picture.
    let deadline;
    return Promise.race([ready, new Promise(resolve => { deadline = setTimeout(resolve, 3000); })])
      .finally(() => clearTimeout(deadline));
  }
  async function updateDisplayedLooks() {
    if (!usesLooks) return;
    while (rebuildWork) await rebuildWork;
    if (disposed || !twin) return;
    const previous = twin.looks?.byCopy, next = resolveLooks(plan, lookKit(), lookStore)?.byCopy;
    if (previous?.size === next?.size && (!next || [...next].every(([id,key]) => previous.get(id) === key))) return;
    await view.rebuild(plan, {yardLater:true});
  }
  const materialBindings = new Map();
  scene.environment = environment;
  scene.background = sky.clearCube;
  const state = { view: 'ext', time: editor ? 'day' : 'now', previewHour:null, camera: 'front', unlit: false, viewMode: 'lit', gameView: false, liveWeather:false, weatherPreview:null, seasonPreview:null };
  const unlit = createUnlit();
  const modeMaterials = createModeMaterials();
  const wireframeBackground = new THREE.Color('#171e27');
  const warmedModeKeys = new Set();
  const yardDetached = root => {
    if (!yardGroup || !root || root !== twin?.root) return false;
    for (let p = yardGroup; p; p = p.parent) if (p === root) return false;
    return true;
  };
  const applyModeToRoots = (root, mode) => {
    modeMaterials.apply(root, mode);
    if (yardDetached(root)) modeMaterials.apply(yardGroup, mode);
  };
  const applyActiveMode = (root = twin?.root) => {
    if (state.unlit) { unlit.apply(root); return; }
    if (state.viewMode === 'wireframe' || state.viewMode === 'clay') applyModeToRoots(root, state.viewMode);
  };
  const restoreMode = () => { unlit.restore(); modeMaterials.restore(); };
  const standinKey = (object, material, cast, receive) =>
    `${material.uuid}:${!!object.isInstancedMesh}:${!!object.isSkinnedMesh}:${!!object.instanceColor}:${!!object.morphTexture}:${cast}:${receive}:${object.layers.mask}`;
  function programStandin(object, material, cast, receive) {
    const standin = object.isInstancedMesh ? new THREE.InstancedMesh(object.geometry, material, 1)
      : object.isSkinnedMesh ? new THREE.SkinnedMesh(object.geometry, material)
      : new THREE.Mesh(object.geometry, material);
    standin.castShadow = cast; standin.receiveShadow = receive;
    standin.layers.mask = object.layers.mask;
    if (object.isInstancedMesh) { standin.instanceColor = object.instanceColor; standin.morphTexture = object.morphTexture; }
    if (object.isSkinnedMesh && object.skeleton) standin.bind(object.skeleton, object.bindMatrix);
    return standin;
  }
  function warmViewMode(mode) {
    if (!compileFor || !twin || !['wireframe', 'litwire', 'clay'].includes(mode)) return;
    const warmGroup = new THREE.Group();
    const roots = yardDetached(twin.root) ? [twin.root, yardGroup] : [twin.root];
    const renderTarget = mode === 'clay' ? (post?.target || null) : null;
    const targetTag = renderTarget ? 'post' : 'canvas';
    for (const root of roots) {
      root?.traverse?.(object => {
        if (shouldSkipModeObject(object)) return;
        const materials = [].concat(object.material).map(m =>
          mode === 'litwire' ? modeMaterials.replacement(m, 'litwire') : m);
        for (const material of materials) {
          if (!material) continue;
          const cast = mode === 'clay' ? !!object.castShadow : false;
          const receive = mode === 'clay' ? !!object.receiveShadow : false;
          const key = `${mode}:${targetTag}:${standinKey(object, material, cast, receive)}`;
          if (warmedModeKeys.has(key)) continue;
          warmedModeKeys.add(key);
          warmGroup.add(programStandin(object, material, cast, receive));
        }
      });
    }
    const pending = [];
    if (warmGroup.children.length) {
      pending.push(compileBehind(warmGroup, camera, scene, { renderTarget }));
    }
    if (mode === 'litwire' && post && !warmedModeKeys.has('litwire:depthBlit')) {
      warmedModeKeys.add('litwire:depthBlit');
      const blitReady = post.warmDepthBlit?.();
      if (blitReady) pending.push(blitReady);
    }
    if (!pending.length) return;
    if (!compiling++) holdSince = performance.now();
    Promise.all(pending).catch(error => console.warn('View mode shader warm-up failed', error)).finally(() => {
      if (!--compiling && !disposed) render();
    });
  }
  let viewing = null;
  let birdSeconds=0;
  let shadowAutoUpdate;
  let clock = null, previewIdle = null, timeTimer = null, timeLook = null, tierLook, shadowedLook, lastShadowUpdate = -Infinity;
  const ORTHO_HORIZON_DIRS = { front: [0, 0, -1], back: [0, 0, 1], left: [1, 0, 0], right: [-1, 0, 0] };
  const orthoBackgrounds = {
    front: new THREE.Color(), back: new THREE.Color(), left: new THREE.Color(), right: new THREE.Color(),
  };
  // r187 ACESFilmicToneMapping for Color backgrounds: post.js linearBackground()
  // inverts ACES before RenderPass and OutputPass re-applies it, while the plain
  // low-tier canvas clears directly without tone mapping. Pre-tone-mapping the
  // horizon radiance matches the 3D skybox on both paths.
  const ACES_INPUT = new THREE.Matrix3().set(.59719, .35458, .04823, .076, .90834, .01566, .0284, .13383, .83777);
  const ACES_OUTPUT = new THREE.Matrix3().set(1.60475, -.53108, -.07367, -.10208, 1.10813, -.00605, -.00327, -.07276, 1.07602);
  const orthoToneScratch = new THREE.Vector3();
  function toneMapOrthoSky(radiance, target) {
    const clamp = v => Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
    if (renderer3.toneMapping !== THREE.ACESFilmicToneMapping) {
      return target.setRGB(clamp(radiance.r), clamp(radiance.g), clamp(radiance.b));
    }
    const exposure = Number.isFinite(renderer3.toneMappingExposure) ? Math.max(0, renderer3.toneMappingExposure) : 1;
    orthoToneScratch.set(Math.max(0, radiance.r), Math.max(0, radiance.g), Math.max(0, radiance.b))
      .multiplyScalar(exposure / .6).applyMatrix3(ACES_INPUT);
    const fit = x => (x * (x + .0245786) - .000090537) / Math.max(x * (.983729 * x + .432951) + .238081, 1e-4);
    orthoToneScratch.set(fit(orthoToneScratch.x), fit(orthoToneScratch.y), fit(orthoToneScratch.z)).applyMatrix3(ACES_OUTPUT);
    return target.setRGB(clamp(orthoToneScratch.x), clamp(orthoToneScratch.y), clamp(orthoToneScratch.z));
  }
  let nightBrightness = readNightBrightness();
  const clockNow = () => clock ? new Date(clock) : new Date();
  let liveLamps = false;
  let weatherEntity = null, lastWeather = '', groundWeather = {}, weatherPoll = null;
  const liveWeatherClock=createWeatherClock();
  const weatherPreview=createWeatherPreview(()=>{
    state.weatherPreview=weatherPreview.get()?.preview || null;
    updateTime(false,true);
  });
  const seasonPreview=createSeasonPreview(()=>{
    state.seasonPreview=seasonPreview.get();
    updateTime(false,true);
  });
  function currentWeather() {
    const preview=weatherPreview.get();
    if(preview)return preview;
    if(editor && !state.liveWeather)return neutralWeather();
    const states=view.live?.peek?.(), stale=view.live?.stale?.();
    const entity=states ? pickWeather(states,weatherEntity,stale ?? true) : sourceEntity(groundWeather);
    const sensors={...groundWeather.source?.sensors};
    for(const [role,sensor] of Object.entries(sensors)){
      if(states && sensor.entity && Object.hasOwn(states,sensor.entity))sensors[role]={...states[sensor.entity],unit:states[sensor.entity]?.attributes?.unit_of_measurement};
    }
    // Modern HA forecasts arrive only through the server's hourly service read.
    // Never reuse one for a different condition after an existing-stream push.
    const values=groundWeather.source?.values;
    const observed=entity && values?.condition===entity.state && Number.isFinite(values.precipitation)
      ? {...entity,normalizedRate:values.precipitation} : entity;
    return liveWeatherClock(observed,groundWeather,sensors);
  }
  let bounds = { x: 19, y: 11, span: 38 };
  let framed = false, cameraMoved = false;
  controls.addEventListener('start', () => { cameraMoved = true; });
  let lastStats = { drawCalls: 0, triangles: 0, tier: reportedTier, fps: 0 };
  let probeRun = null, fps = 0, fpsFrames = 0, fpsSince = performance.now();
  let visibleLevels = null, sheet = null, sheetSpec = null, sheetRevision = 0;
  const reflections = createReflectionProbes({scene, renderer:renderer3, tier,
    sceneLinking: !editor && bakes ? () => compiling > 0 || linking > 0 || programQueue?.linking() ||
      renderer3.info.programs?.some(program => !programReady(program)) : null,
    queueCompile:programQueue ? (objects, options) => queuePrograms(objects, options) : null,
    compile:compileFor ? objects => {
      const target = new THREE.Group(), keys = new Set();
      for (const object of objects) for (const material of [].concat(object.material)) {
        if (!material) continue;
        const cast = !!object.castShadow, receive = !!object.receiveShadow;
        const key = standinKey(object, material, cast, receive);
        if (keys.has(key)) continue;
        keys.add(key); target.add(programStandin(object, material, cast, receive));
      }
      return compileBehind(target,camera,scene);
    } : null,
    extras:() => [sky.object, precipitation.group, eaves.group, seasonTouches.group, sheet?.object, ...selectionLines], sky:() => sky.cube, uncut:options => viewing?.uncut?.(options)});
  reflections.setMirrorStillHz(stage?.mirror_still_hz ?? 10);
  reflections.setProbeCloudSeconds(stage?.probe_cloud_s ?? 30);
  const raycaster = new THREE.Raycaster(); raycaster.layers.set(PICK_LAYER);
  const pickInv = new THREE.Matrix4(), pickLocalPt = new THREE.Vector3(), pickFloorPt = new THREE.Vector3(), pickLocalRay = new THREE.Ray();
  const visible = object => { for (let o = object; o; o = o.parent) if (!o.visible) return false; return true; };
  const partPickable = (object, group, proxy) => {
    if (!object.visible || pieceVisibility?.hidden(object.userData)) return false;
    if (object.userData.part === 'ceiling' && group.parent === twin.groups.roof
      && viewing && viewing.roofAlpha(object.userData.buildingId) < .5) return false;
    if (visible(group) && !viewing?.faded(group)) return true;
    // Top-floor ceilings live in the roof group. Keep a drawn, visible
    // ceiling pickable when only its roof group was hidden, while a
    // ceiling hidden in a floor cutaway (state.view !== 'ext') stays off.
    return object.userData.part === 'ceiling' && group.parent === twin.groups.roof
      && state.view === 'ext' && visible(proxy);
  };
  const faded = new Map();
  const fadeCopies = new Map();
  let editableLevel = null, selectionStyle = null, boundsCache = null, selectionBoundsRevision = 0;
  const hoverBoxCache = new Map();
  const invalidateSelectionBounds = () => { boundsCache = null; hoverBoxCache.clear(); ++selectionBoundsRevision; };
  // Deferred yard adoption changes the rendered bounds without a camera move.
  // Existing handles and overlays already share this projection redraw hook.
  const redrawAfterYard = () => {
    bakedViewer?.modelsChanged();
    controls.dispatchEvent({ type: 'change' });
  };
  el.addEventListener('twinyardrebuilt', redrawAfterYard);
  const selectedMaterials = new Map(), selectionMaterials = new Set(), selectionLines = [];
  const selectionWarm = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(1, 0, 0)]),
    new THREE.LineBasicMaterial({ fog: false, color: 0x52ccff, transparent: true, depthTest: false }));
  const selectionBoxWarm = new THREE.Box3Helper(new THREE.Box3(new THREE.Vector3(), new THREE.Vector3(1, 1, 1)), 0x52ccff);
  Object.assign(selectionBoxWarm.material, { fog: false, transparent: true, depthTest: false });
  let selectionPiecesRevision = null;
  const focusStyle = createSelectionFocus({ warmState: () => state.viewMode, compile: target => {
    applyActiveMode(target);
    return view.compileModelMaterials(target);
  }, render: () => {
    applyActiveMode(twin?.root);
    render();
  }, failed: error => el.dispatchEvent(new CustomEvent('twinerror', { detail: error })) });
  function selectedFrame() {
    const selected = selectionStyle?.selected;
    return ['room', 'porch'].includes(selected?.kind) ? selected
      : selected?.kind === 'level' ? { ...selected, level: selected.id } : selectionStyle?.room;
  }
  function restoreSelection({ focus = true } = {}) {
    restoreMode();
    if (focus) focusStyle.restore();
    for (const line of selectionLines) { line.removeFromParent(); line.geometry.dispose(); line.material.dispose(); }
    selectionLines.length = 0;
    for (const [object, material] of selectedMaterials) object.material = material;
    selectedMaterials.clear();
    selectionMaterials.forEach(material => material.dispose()); selectionMaterials.clear();
  }
  function paintSelection({ renderNow = true } = {}) {
    restoreSelection({ focus: state.gameView });
    if (state.gameView || !twin || !selectionStyle) {
      selectionPiecesRevision = twin?.pieces.revision;
      applyActiveMode(twin?.root);
      if (renderNow && twin) render();
      return;
    }
    const { selected, hover, room } = selectionStyle;
    const members = Array.isArray(selectionStyle.members) ? selectionStyle.members : selected ? [selected] : [];
    const style = getComputedStyle(el.closest('.editor-shell') || el);
    const accent = new THREE.Color(style.getPropertyValue('--editor-accent').trim() || '#52ccff');
    const wallTint = new THREE.Color(style.getPropertyValue('--editor-room-wall').trim() || '#9b7cdb');
    selectionPiecesRevision = twin.pieces.revision;
    const tints = members.filter(m => (m.building ?? m.buildingId) != null && !['room','porch','level'].includes(m.kind)).flatMap(m => {
      const id=m.id ?? m.pieceId, building=m.building ?? m.buildingId ?? null;
      const ids=m.kind === 'roof' ? [id,...(plan.buildings?.find(b=>b.id===building)?.roof?.sections || []).filter(s=>s.roof===id).map(s=>s.id)] : [id];
      return ids.map(pieceId=>({kind:m.kind,building,pieceId}));
    });
    view.selectionReady = focusStyle.apply(twin.root, room, accent.getHex(), wallTint.getHex(),
      { pieces: twin.pieces, site: twin.groups.site, yard: yardGroup, piecesRevision: selectionPiecesRevision, members:room ? tints.filter(m=>['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(m.kind)) : tints });
    const single = members.length <= 1;
    for (const member of members) outline(member, false, { single });
    outline(hover, true, { single: true });
    if (renderNow) render();
  }
  function currentSelectionBoxes({ fresh = false } = {}) {
    if (fresh || !boundsCache) {
      const list = selectionBoxes({ twin, yard: twin?.groups.site || yardGroup, scene, plan, visible });
      const map = new Map(list.map(e => [JSON.stringify([e.buildingId ?? null, e.pieceId]), e]));
      boundsCache = { list, map };
    }
    return boundsCache;
  }
  function lookupSelectionBox(pick, { single = false } = {}) {
    const id = pick.id ?? pick.pieceId, buildingId = pick.building ?? pick.buildingId ?? null;
    const key = JSON.stringify([buildingId, id]);
    if (boundsCache) return boundsCache.map.get(key) || null;
    if (single) {
      if (hoverBoxCache.has(key)) return hoverBoxCache.get(key);
      const entry = selectionBoxFor({ yard: twin?.groups.site || yardGroup, scene, plan, visible, pieceId: id, buildingId, kind: pick.kind });
      hoverBoxCache.set(key, entry);
      return entry;
    }
    return currentSelectionBoxes().map.get(key) || null;
  }
  function selectionFocus() {
    const focus = new THREE.Box3();
    const members = selectionStyle?.members?.length ? selectionStyle.members : selectionStyle?.selected ? [selectionStyle.selected] : [];
    for (const pick of members) { const row = lookupSelectionBox(pick); if (row) focus.union(row.box); }
    return { focus, members };
  }
  function orthoSceneBox(all = currentSelectionBoxes({ fresh: true }).list) {
    const box = new THREE.Box3();
    for (const row of all) box.union(row.box);
    for (const [x, y] of plan.site?.lot || []) box.expandByPoint(new THREE.Vector3(x * FT, 0, -y * FT));
    if (box.isEmpty()) box.setFromCenterAndSize(new THREE.Vector3(bounds.x * FT, 0, -bounds.y * FT), new THREE.Vector3(bounds.span * FT, 10, bounds.span * FT));
    return box;
  }
  function placeOrthoDepth(target, axis, focus, sceneBox = orthoSceneBox()) {
    sceneBox.union(focus);
    const sphere = sceneBox.getBoundingSphere(new THREE.Sphere());
    const radius = Math.max(1, sphere.radius + target.distanceTo(sphere.center)), margin = Math.max(1, radius * .05);
    camera.position.copy(target).addScaledVector(axis, radius + margin);
    camera.near = .1; camera.far = 2 * radius + 2 * margin;
  }
  function fitOrthoFocus(focus) {
    // Fit the focused bounds in screen space, including height in side views.
    const inverse = camera.matrixWorldInverse, projected = new THREE.Box3();
    for (const x of [focus.min.x, focus.max.x]) for (const y of [focus.min.y, focus.max.y]) for (const z of [focus.min.z, focus.max.z])
      projected.expandByPoint(new THREE.Vector3(x, y, z).applyMatrix4(inverse));
    const size = projected.getSize(new THREE.Vector3()), aspect = Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight);
    camera.top = Math.max(.5, size.y * .6, size.x * .6 / aspect); camera.bottom = -camera.top; camera.zoom = 1;
  }
  function fallbackSiteBox(id) {
    const site = siteRecord(plan, id);
    if (!site) return null;
    const box = new THREE.Box3();
    if(site.kind==='fireplaces'){
      const fp=yardFireplace(site.piece),frame=yardFireplaceFrame(site.piece,(x,y)=>groundAt(plan,x,y));
      const top=frame.floor+fp.height_ft+fp.chimney.height_ft+(fp.chimney.height_ft?4/12:0);
      for(const [x,y] of yardFireplaceOutline(site.piece)){box.expandByPoint(new THREE.Vector3(x*FT,frame.bottom*FT,-y*FT));box.expandByPoint(new THREE.Vector3(x*FT,top*FT,-y*FT));}
      return {box,kind:site.kind};
    }
    if (siteShapeKinds.includes(site.kind)) {
      for (const [x, y] of sitePoints(site.piece)) {
        const z = groundAt(plan, x, y) + (site.piece.elevation || 0);
        const rad = site.piece.at ? (site.piece.radius || 2) : 0.3;
        box.expandByPoint(new THREE.Vector3((x - rad) * FT, z * FT, -(y + rad) * FT));
        box.expandByPoint(new THREE.Vector3((x + rad) * FT, (z + (site.piece.height || 1)) * FT, -(y - rad) * FT));
      }
    } else if (site.piece.at) {
      const [x, y] = site.piece.at;
      const h = (site.kind === 'planting' ? site.piece.height || 4 : 3) * (site.piece.scale ?? 1);
      const rad = site.kind === 'planting' ? Math.max(1, h * 0.18) : 2 * (site.piece.scale ?? 1);
      const z = groundAt(plan, x, y) + (site.piece.elevation || 0);
      box.expandByPoint(new THREE.Vector3((x - rad) * FT, z * FT, -(y + rad) * FT));
      box.expandByPoint(new THREE.Vector3((x + rad) * FT, (z + h) * FT, -(y - rad) * FT));
    }
    return box.isEmpty() ? null : { box, kind: site.kind };
  }
  function outline(pick, isHover, { single = false } = {}) {
    if (!pick) return;
    const id = pick.id ?? pick.pieceId;
    const buildingId = pick.building ?? pick.buildingId ?? null;
    if (!id) return;
    const accent = new THREE.Color(getComputedStyle(el.closest('.editor-shell') || el).getPropertyValue('--editor-accent').trim() || '#52ccff');
    if (pick.kind === 'level') {
      // Aggregate retained boxes; outlining every proxy on a floor builds
      // hundreds of EdgesGeometry buffers on the selection frame.
      twin.root.updateMatrixWorld(true);
      const box = new THREE.Box3();
      for (const [key, record] of twin.pieceBounds) {
        if (record.data.buildingId !== buildingId || record.data.ghost) continue;
        const proxy = twin.pickObjects.get(key);
        if (proxy && !visible(proxy)) continue;
        if (pick.kind === 'level') {
          let level = null;
          for (let p = record.group; p && !level; p = p.parent) level = p.userData.levelKey;
          if (level !== `${buildingId}:${id}`) continue;
        }
        box.union(record.box.clone().applyMatrix4(record.group.matrixWorld));
      }
      if (!box.isEmpty()) {
        const helper = new THREE.Box3Helper(box, accent);
        Object.assign(helper.material, { fog: false, transparent: true, opacity: isHover ? .65 : 1, depthTest: false });
        Object.assign(helper.userData, { pieceId: id, buildingId, kind: pick.kind, isHover });
        helper.renderOrder = isHover ? 11 : 10; scene.add(markEditorOverlay(helper)); selectionLines.push(helper);
      }
      return;
    }
    if (pick.kind === 'bed_plant') {
      const found = findBedPlant(plan, pick, plantMixMap());
      if (!found) return;
      const plantBox = new THREE.Box3();
      if (yardGroup && visible(yardGroup)) {
        yardGroup.updateMatrixWorld(true);
        for (const child of yardGroup.children) {
          if (child.userData.bedPlantsFor !== found.bedId || !visible(child)) continue;
          child.traverse(o => {
            if (!o.isMesh || !visible(o) || o.userData.bedPlantKey !== found.key || !o.geometry) return;
            if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
            if (o.geometry.boundingBox && !o.geometry.boundingBox.isEmpty()) {
              plantBox.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));
            }
          });
        }
      }
      if (plantBox.isEmpty()) {
        const [x, y] = found.plant.at, [w, d, h] = found.plant.size;
        const z = bedPlantBase(plan, found.bed, found.plant.at);
        plantBox.expandByPoint(new THREE.Vector3((x - w / 2) * FT, z * FT, -(y + d / 2) * FT));
        plantBox.expandByPoint(new THREE.Vector3((x + w / 2) * FT, (z + h) * FT, -(y - d / 2) * FT));
      }
      const helper = new THREE.Box3Helper(plantBox, accent);
      Object.assign(helper.material, { depthTest: false, fog: false, transparent: true, opacity: isHover ? .65 : 1 });
      helper.renderOrder = isHover ? 11 : 10;
      helper.userData.selectionKey = `:${id}`;
      Object.assign(helper.userData, { pieceId: id, kind: 'bed_plant', bedId: found.bedId, bedPlantKey: found.key, buildingId: null, isHover });
      scene.add(markEditorOverlay(helper));
      selectionLines.push(helper);
      const poly = found.bed.polygon || [];
      if (poly.length >= 3) {
        const points = poly.slice();
        if (points.length > 1 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1]) points.pop();
        const loop = points.flatMap((a, i) => groundSamples(plan, a, points[(i + 1) % points.length])
          .sort((p, q) => Math.hypot(p[0] - a[0], p[1] - a[1]) - Math.hypot(q[0] - a[0], q[1] - a[1])).slice(0, -1))
          .filter((p, i, all) => !i || p[0] !== all[i - 1][0] || p[1] !== all[i - 1][1]);
        if (loop.length > 1 && loop[0][0] === loop.at(-1)[0] && loop[0][1] === loop.at(-1)[1]) loop.pop();
        const geometry = new THREE.BufferGeometry().setFromPoints([...loop, loop[0]].map(p =>
          new THREE.Vector3(p[0], bedPlantBase(plan, found.bed, p) + .04, -p[1])));
        const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ fog: false, color: accent, transparent: true, opacity: isHover ? .4 : .75, depthTest: false }));
        Object.assign(line.userData, { pieceId: found.bedId, kind: 'beds', bedOutlineFor: id, isHover });
        line.renderOrder = 10;
        twin.root.add(markEditorOverlay(line));
        selectionLines.push(line);
      }
      return;
    }
    const yard = !buildingId && [...(plan.site?.yard_rooms || []), ...(plan.site?.mow_zones || [])].find(r => r.id === id);
    if (yard) {
      const points = yard.polygon.slice();
      if (points.length > 1 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1]) points.pop();
      const loop = points.flatMap((a, i) => groundSamples(plan, a, points[(i + 1) % points.length])
        .sort((p, q) => Math.hypot(p[0] - a[0], p[1] - a[1]) - Math.hypot(q[0] - a[0], q[1] - a[1])).slice(0, -1))
        .filter((p, i, all) => !i || p[0] !== all[i - 1][0] || p[1] !== all[i - 1][1]);
      if (loop.length > 1 && loop[0][0] === loop.at(-1)[0] && loop[0][1] === loop.at(-1)[1]) loop.pop();
      const geometry = new THREE.BufferGeometry().setFromPoints([...loop, loop[0]].map(p =>
        new THREE.Vector3(p[0], groundAt(plan, ...p) + .06, -p[1])));
      const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ fog: false, color: accent, transparent: true, opacity: isHover ? .4 : .65, depthTest: false }));
      Object.assign(line.userData, { pieceId: id, kind: pick.kind === 'mow_zones' ? 'mow_zones' : 'yard_room' });
      line.userData.isHover = isHover; line.renderOrder = 10; twin.root.add(markEditorOverlay(line)); selectionLines.push(line); return;
    }
    const bldg = buildingId ? plan.buildings.find(b => b.id === buildingId) : null;
    const broad = ['building','roof','level'].includes(pick.kind);
    const ownKey = ownerKey(buildingId, id, pick), own = !broad && buildingId != null ? twin.pieceBounds.get(ownKey) : null;
    const keys = own ? [[ownKey,own]] : !broad && buildingId != null ? [] : [...twin.pieceBounds].filter(([, { data }]) => data.buildingId === buildingId
      && (data.pieceId === id || pick.kind === 'building' && !['porch_post','porch_stair','porch_door','porch_fireplace'].includes(data.kind)
        || (pick.kind === 'roof' && bldg?.roof?.sections?.find(s => s.id === data.pieceId)?.roof === id)
        || pick.kind === 'level'
          && bldg?.levels.some(l => l.id === id)
          && twin.pickObjects.get(ownerKey(data.buildingId, data.pieceId, data))?.parent?.userData.levelKey === `${buildingId}:${id}`));
    for (const [key] of keys) {
      const proxy = twin.pickObjects.get(key); if (!proxy?.geometry.attributes.position?.count) continue;
      const material = new THREE.LineBasicMaterial({ fog: false, color: accent, transparent: true, opacity: isHover ? .65 : 1, depthTest: false });
      let geometry;
      const b = bldg, r = b?.rooms?.find(r => r.id === id);
      if (r && pick.kind === 'room') {
        const z = roomFloor(b.levels.find(l => l.id === r.level), r) + .04;
        geometry = new THREE.BufferGeometry().setFromPoints([...r.polygon, r.polygon[0]].map(p => new THREE.Vector3(p[0], z, -p[1])));
      } else if (proxy.userData.outlinePositions) {
        const outline = new THREE.BufferGeometry();
        outline.setAttribute('position', new THREE.BufferAttribute(proxy.userData.outlinePositions, 3));
        geometry = new THREE.EdgesGeometry(outline); outline.dispose();
      } else geometry = new THREE.EdgesGeometry(proxy.geometry);
      const line = r && pick.kind === 'room' ? new THREE.Line(geometry, material) : new THREE.LineSegments(geometry, material);
      line.userData.selectionKey = key;
      Object.assign(line.userData, proxy.userData);
      line.userData.isHover = isHover;
      line.userData.roomOutline = !!r && pick.kind === 'room';
      line.renderOrder = isHover ? 11 : 10; proxy.parent.add(markEditorOverlay(line)); selectionLines.push(line);
    }
    if (keys.length) return;
    // Non-building pieces (yard items, instanced plants, fixtures): use the
    // shared rendered bounds from selection_bounds.js (zero new samplers/uniforms).
    let entry = lookupSelectionBox(pick, { single });
    let fallbackBox = false;
    if (!entry && !isHover && !buildingId && !pieceVisibility?.hidden({ id, kind: pick.kind })) {
      entry = fallbackSiteBox(id);
      fallbackBox = !!entry;
    }
    if (!entry) return;
    const helper = new THREE.Box3Helper(entry.box.clone(), accent);
    helper.material.depthTest = false;
    helper.material.fog = false;
    helper.material.transparent = true;
    helper.material.opacity = isHover ? .65 : 1;
    helper.renderOrder = isHover ? 11 : 10;
    helper.userData.selectionKey = `${buildingId ?? ''}:${id}`;
    Object.assign(helper.userData, { pieceId: id, kind: pick.kind ?? entry.kind ?? null, buildingId, isHover, fallbackBox });
    scene.add(markEditorOverlay(helper));
    selectionLines.push(helper);
  }
  function paintHover() {
    for (let i = selectionLines.length - 1; i >= 0; i--) {
      const line = selectionLines[i];
      if (!line.userData.isHover) continue;
      line.removeFromParent(); line.geometry.dispose(); line.material.dispose(); selectionLines.splice(i, 1);
    }
    if (twin && !state.gameView) outline(selectionStyle?.hover, true, { single: true });
    render();
  }
  function restoreFloors() {
    restoreMode();
    for (const [object, material] of faded) {
      // Only this owner's fade copy may be disposed. Model warm-up updates the
      // saved floor material, never the temporary faint copy on the mesh.
      const copy = fadeCopies.get(object);
      if (object.material === copy) object.material = material;
      [].concat(copy || []).forEach(m => m.dispose());
    }
    faded.clear(); fadeCopies.clear();
  }
  function floorFrame(key) {
    const building = plan.buildings.find(b => b.levels.some(l => `${b.id}:${l.id}` === key));
    const level = building?.levels.find(l => `${building.id}:${l.id}` === key);
    return building && { building, level, elevation: buildingGround(plan, building) + (building.base || 0) + level.elevation };
  }
  // The selected room on this floor, else the floor's walls, in lot feet.
  function floorFocus(frame) {
    const room = selectedFrame();
    const focused = room?.building === frame.building.id && room.level === frame.level.id
      ? [...frame.building.rooms, ...allPorches(frame.building)].find(r => r.id === room.id)?.polygon : null;
    const points = focused || frame.building.walls.filter(w => w.level === frame.level.id).flatMap(w => [w.from, w.to]);
    const angle = (frame.building.rotation || 0) * Math.PI / 180;
    const world = points.map(([x, y]) => [Math.cos(angle) * x - Math.sin(angle) * y + (frame.building.position?.[0] || 0),
      Math.sin(angle) * x + Math.cos(angle) * y + (frame.building.position?.[1] || 0)]);
    const xs = world.map(p => p[0]), ys = world.map(p => p[1]);
    return world.length ? { x: (Math.min(...xs) + Math.max(...xs)) / 2, y: (Math.min(...ys) + Math.max(...ys)) / 2,
      span: Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) } : bounds;
  }
  // Optional height is in feet above the level, using the same live camera
  // and building transform as the floor point.
  function projectFloor(x, y, key, height = 0) {
    const frame = floorFrame(key); if (!frame) return null;
    const b = frame.building, a = (b.rotation || 0) * Math.PI / 180;
    const wx = Math.cos(a) * x - Math.sin(a) * y + (b.position?.[0] || 0);
    const wy = Math.sin(a) * x + Math.cos(a) * y + (b.position?.[1] || 0);
    camera.updateMatrixWorld(true);
    const p = new THREE.Vector3(wx * FT, (frame.elevation + height) * FT, -wy * FT).project(camera);
    const r = renderer3.domElement.getBoundingClientRect();
    return [r.left + (p.x + 1) * r.width / 2, r.top + (1 - p.y) * r.height / 2];
  }
  const pieceOwnerKeys = new WeakMap();
  function ownerKey(buildingId, id, pick = {}, building = null) {
    const b = building?.id === buildingId ? building : plan.buildings.find(b => b.id === buildingId);
    if (!b) return `${buildingId}:${id}`;
    if (!pieceOwnerKeys.has(b)) pieceOwnerKeys.set(b, createPieceOwnerKey(b));
    return pieceOwnerKeys.get(b)({...pick, pieceId:id});
  }
  function pieceKey(id, buildingId, pick = {}) {
    if (!twin) return null;
    if (buildingId !== undefined) {
      const key = ownerKey(buildingId, id, pick);
      return twin.pieces.has(key) ? key : null;
    }
    const matches = [...twin.pieceBounds].filter(([, record]) => record.data.pieceId === id);
    return matches.length === 1 ? matches[0][0] : null;
  }
  function pieceBox(id, buildingId, pick = {}) {
    if (!twin) return null;
    twin.root.updateMatrixWorld(true);
    const bounds = twin.pieceBounds.get(pieceKey(id, buildingId, pick));
    return bounds ? bounds.box.clone().applyMatrix4(bounds.group.matrixWorld) : null;
  }
  function pickIntersections(clientX, clientY, { skip = [], skipIds = [], water = false } = {}) {
    if (!twin) return { hits: [], waterHits: [] };
    const rect = renderer3.domElement.getBoundingClientRect();
    if (clientX < rect.left || clientX >= rect.right || clientY < rect.top || clientY >= rect.bottom) return { hits: [], waterHits: [] };
    twin.root.updateMatrixWorld(true); camera.updateMatrixWorld(true);
    raycaster.setFromCamera(new THREE.Vector2((clientX - rect.left) / rect.width * 2 - 1, 1 - (clientY - rect.top) / rect.height * 2), camera);
    // The plan camera reaches pieces beneath the roof, as a floor editor
    // must; perspective views can select the roof itself.
    const candidates = [...twin.pickObjects.values()].filter(o => {
      const room = selectionStyle?.room, data = o.userData;
      if (state.gameView && (data.ghost || data.editorOverlay)) return false;
      if (room && (data.buildingId !== room.building || !room.allowed.includes(data.pieceId) && !room.allowed.includes(data.parentPieceId))) return false;
      if (!visible(o) || viewing?.faded(o) || (state.camera === 'top' && o.userData.kind === 'roof')) return false;
      if (camera.isOrthographicCamera && state.view !== 'ext') {
        for (let p = o; p; p = p.parent) if (p.userData.levelKey) return p.userData.levelKey === state.view;
      }
      return true;
    });
    // Hand plants have no structural proxies and live on layer 0 rather than
    // PICK_LAYER. Each instance resolves to its carrier's normal piece identity
    // for picks, skips and selection focus.
    const rawHits = raycaster.intersectObjects(candidates, false);
    if (!selectionStyle?.room && !skip.includes('planting')) {
      const plantHits = [];
      yardGroup?.traverse(o => {
        if (!o.isInstancedMesh || !o.userData.plantInstances || !visible(o) || viewing?.faded(o)) return;
        const meshHits = [];
        o.raycast(raycaster, meshHits);
        if (!meshHits.length) return;
        const nearest = new Map();
        for (const hit of meshHits) {
          const prev = nearest.get(hit.instanceId);
          if (!prev || hit.distance < prev.distance) nearest.set(hit.instanceId, hit);
        }
        for (const hit of nearest.values()) plantHits.push(hit);
      });
      if (!viewing && !skip.includes('bed_plant') && yardGroup && visible(yardGroup)) {
        const nearestBedPlant = new Map();
        for (const child of yardGroup.children) {
          const bedId = child.userData.bedPlantsFor;
          if (!bedId || !visible(child)) continue;
          const record = child.userData.bedPlantRecord;
          if (!record?.plants?.length) continue;
          let cached = child.userData.bedPlantWorldBox;
          if (!cached || !cached.matrix.equals(child.matrixWorld)) {
            const box = new THREE.Box3().setFromObject(child);
            if (box.isEmpty()) continue;
            cached = { box, matrix: child.matrixWorld.clone() };
            Object.defineProperty(child.userData, 'bedPlantWorldBox', { value: cached, configurable: true, writable: true });
          }
          if (!raycaster.ray.intersectsBox(cached.box)) continue;
          const meshHits = [];
          const visitBed = node => {
            if (!visible(node)) return;
            if (node.isMesh && !node.layers.isEnabled(PICK_LAYER)) node.raycast(raycaster, meshHits);
            for (const sub of node.children) visitBed(sub);
          };
          visitBed(child);
          for (const hit of meshHits) {
            const plant = pickBedPlantAt(record, [hit.point.x / FT, -hit.point.z / FT], { hitKey: hit.object.userData.bedPlantKey });
            if (!plant) continue;
            const pieceId = bedPlantRefId(bedId, plant.key);
            const prev = nearestBedPlant.get(pieceId);
            if (!prev || hit.distance < prev.distance) {
              nearestBedPlant.set(pieceId, { ...hit, object: { userData: { kind: 'bed_plant', pieceId, bedId, bedPlantKey: plant.key, buildingId: null } } });
            }
          }
        }
        for (const hit of nearestBedPlant.values()) plantHits.push(hit);
      }
      if (plantHits.length) { rawHits.push(...plantHits); rawHits.sort((a, b) => a.distance - b.distance); }
    }
    const hits = rawHits.map(handPlantHit).filter(hit => {
      const { kind, buildingId, pieceId } = hit.object.userData;
      if (skipIds.includes(pieceId) || skipIds.includes(`${buildingId}:${pieceId}`) || skip.includes(kind) || ['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(kind) && skip.includes('room')) return false;
      if (viewing && hit.point.y > viewing.cutAt(hit.object) + .02) return false;
      if (kind !== 'room') return true;
      const room = plan.buildings.find(b => b.id === buildingId)?.rooms?.find(r => r.id === pieceId);
      if (!room?.polygon?.length) return true;
      // Room proxies enclose the slab. Reject the empty corners of concave
      // rooms so a ray cannot select their floor through a neighbour.
      const point = hit.object.parent.worldToLocal(hit.point.clone()), x = point.x, y = -point.z;
      return contains(room.polygon, [x, y]);
    });
    // Rank actual column and screen surfaces by distance. The slab proxy can
    // surround empty air, so keep its owner directly behind the nearest post.
    const parents = new Map();
    for (const hit of hits) if (['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(hit.object.userData.kind)) {
      const d = hit.object.userData, key = `${d.buildingId}:${d.parentPieceId}`;
      if (!parents.has(key)) parents.set(key, hit);
    }
    for (const [key, post] of parents) {
      const ownerHits = hits.filter(h => `${h.object.userData.buildingId}:${h.object.userData.pieceId}` === key);
      const owner = twin.pickObjects.get(key);
      const parent = ownerHits[0] || (owner && candidates.includes(owner) && {...post,object:owner}); if (!parent) continue;
      const exactHits = [];
      for (const {object,group} of parent.object.userData.partObjects || []) {
        if (!visible(group) || viewing?.faded(group)) continue;
        object.matrixWorld.multiplyMatrices(group.matrixWorld, object.matrix); object.raycast(raycaster, exactHits);
      }
      const screen = exactHits.filter(h => (h.object.userData.part === 'screen' || h.object.userData.part === 'porch_sides') && (!viewing || h.point.y <= viewing.cutAt(h.object)+.02))
        .sort((a,b)=>a.distance-b.distance)[0];
      for (const hit of ownerHits) hits.splice(hits.indexOf(hit),1);
      if (screen && screen.distance < post.distance) {
        parent.distance = screen.distance; parent.point = screen.point; hits.push(parent); hits.sort((a,b)=>a.distance-b.distance);
      } else hits.splice(hits.indexOf(post)+1,0,parent);
    }
    // Water uses the existing drawn geometry, retained through yard batching.
    // It has no structural proxy and adds no selection mesh or draw call. Only a
    // caller that asks gets a water hit, so every other tool still sees open ground.
    const waterHits = [];
    if (water && yardGroup && visible(yardGroup)) for (const object of yardGroup.userData.waterSurfaces || []) {
      object.matrixWorld.multiplyMatrices(yardGroup.matrixWorld, object.matrix);
      object.raycast(raycaster, waterHits);
    }
    waterHits.sort((a, b) => a.distance - b.distance);
    return { hits, waterHits };
  }
  function clearSheet() {
    ++sheetRevision;
    if (sheet?.object) { sheet.object.removeFromParent(); disposeObject(sheet.object); }
    sheet = null;
  }
  function attachSheet() {
    if (!sheet?.object) return;
    sheet.object.removeFromParent();
    const spec = sheetSpec, building = plan.buildings.find(b => b.id === spec.buildingId);
    const level = building?.levels.find(l => l.id === spec.levelId);
    const parent = twin?.groups.levels[`${spec.buildingId}:${spec.levelId}`];
    if (!level || !parent) return;
    const position = building.position || [0, 0];
    sheet.elevationFt = buildingGround(plan, building) + (building.base || 0) + level.elevation;
    sheet.object.position.set(position[0], sheet.elevationFt, -position[1]);
    sheet.object.rotation.y = (building.rotation || 0) * Math.PI / 180;
    parent.add(sheet.object);
  }
  const editFrames = new Set();
  // A room under its roof sees a fraction of the sky. At the yard's full share
  // it sits as bright as the lawn and a window reads as nothing. Lifting the
  // roof away (a floor view, the editor's level buttons) gives the sky back.
  // Covered upward surfaces (porches, overhangs) share this roof fade via
  // stageRing[5].w. One shade model: every face's fill is sky visibility x sky
  // + the rest from the one bounce colour, the hemisphere ground (sunlit ground
  // irradiance x ground albedo) that vertical faces already get. Open up = 1,
  // vertical = .5 (stock hemisphere), covered up = 1 - cover, so the cover
  // block adds cover x (ground - sky) via stageRing[6..8].w.
  let indoorSky = null;
  function applyIndoorSky() {
    let roofFade = 1;
    if (twin) {
      if (viewing) {
        const buildings = plan.buildings || [];
        roofFade = buildings.length ? Math.min(...buildings.map(b => viewing.roofAlpha(b.id))) : 1;
      } else {
        roofFade = twin.groups.roof.visible ? 1 : 0;
      }
    }
    const hInt = state.unlit ? 0 : Math.max(0, ambient.intensity);
    const coverDelta = [
      (ambient.groundColor.r - ambient.color.r) * hInt,
      (ambient.groundColor.g - ambient.color.g) * hInt,
      (ambient.groundColor.b - ambient.color.b) * hInt,
    ];
    stageHaze.set({ roofFade, coverDelta });
    if (!twin || !settings.shadows) return;
    // The meshes are found once a build; their materials are read each frame,
    // because the bake and the level fades swap in copies of their own.
    indoorSky ??= Object.values(twin.groups.levels).map(group => {
      const meshes = [];
      group.traverse(o => { if ([].concat(o.material || []).some(m => INDOOR_ENV_MATERIALS.has(m.name))) meshes.push(o); });
      return { id: group.userData.buildingId, meshes };
    });
    const map = state.unlit ? null : environment;
    for (const { id, meshes } of indoorSky) {
      const roofed = viewing ? viewing.roofAlpha(id) : +twin.groups.roof.visible;
      const share = (timeLook?.environment ?? 0) * (1 + (INDOOR_ENV_SHARE - 1) * roofed);
      for (const mesh of meshes) for (const m of [].concat(mesh.material)) if (INDOOR_ENV_MATERIALS.has(m.name)) { m.envMap = map; m.envMapIntensity = share; }
    }
  }
  const soundMachines = [], soundStates = {};
  const soundArgs = {states: soundStates, stale: true, weather: null, camera, target: controls.target,
    seconds: 0, layout: null, machines: soundMachines, level: null};
  let soundLive = null, soundLayoutDirty = false;
  const soundLayoutChanged = () => {soundLayoutDirty = true;};
  document.addEventListener('chf-house-layout-changed', soundLayoutChanged);
  function viewLevel() {
    const snapshot = view.levels?.snapshot();
    // Yard rooms orbit outdoors with every roof in view.
    return snapshot ? (snapshot.level === 'room' && snapshot.building == null ? 'house' : snapshot.level ?? null)
      : (state.view === 'ext' ? 'house' : 'floor');
  }
  let plantCostFrame = 0;
  function render() {
    if (drawingHeld || !firstPictureReady) return;
    if (!disposed && twin && selectionStyle?.room && selectionPiecesRevision !== twin.pieces.revision) { paintSelection(); return; }
    if (disposed) return;
    if (compiling && performance.now() - holdSince < HOLD_MS) return;
    plantCostFrame++;
    // Precipitation's volume is centred on the eye, which sits outside the
    // scene sphere in editor orthographic views. Its bounded volume would rain
    // beside the house instead of over it; keep surface weather, skip particles.
    const orthoEditing = camera.isOrthographicCamera && state.camera.startsWith('ortho-');
    // The live keeper can replace its layer. Read its current snapshot, without another stream.
    const weather=currentWeather();
    if (weatherLightingKey(weather) !== lastWeather) applyTimeLook();
    else view.weather=weather;
    const mode = state.viewMode;
    const isWireframe = mode === 'wireframe', isClay = mode === 'clay', isLitWire = mode === 'litwire';
    const noPost = state.unlit || isWireframe;
    const hideWeatherFx = state.unlit || isWireframe || isClay;
    if (viewing?.update(performance.now())) applyEveningLights();
    bakedViewer?.beforeRender();
    const flash=clouds.flash(performance.now()/1000,{enabled:(!editor||state.liveWeather||!!state.weatherPreview)&&!hideWeatherFx,
      centre:cloudCentre});
    // Reuse the one existing hemisphere light. No lit-material uniform, light
    // count, program key or device/lamp state changes for a flash.
    ambient.intensity=state.unlit?0:(timeLook?.ambient ?? 1.8)+1.5*flash;
    cloudShadow.frame(performance.now()/1000);
    if(timeLook)timeLook.sun=timeLook.sunClear*cloudShadow.centre();
    neighbourhood?.update(camera);
    applyIndoorSky();
    view.levels?.draw();
    view.cars?.draw();
    view.mowers?.draw();
    // Effect water is unlit: it follows the sun down to a night floor.
    if (twin?.effects) twin.effects.update(view.live?.peek?.() || {}, view.live?.stale?.() ?? true, performance.now() / 1000,
      .18 + .82 * Math.min(1, (timeLook?.sunClear ?? 3) / 3));
    const weatherLevel = viewLevel();
    if (view.sound?.stats().enabled) {
      if (soundLive !== view.live || soundLayoutDirty) {
        soundLive = view.live; soundLayoutDirty = false;
        soundArgs.layout = soundLive?.layout?.() ?? null;
      }
      soundMachines.length = 0;
      const mowers = view.mowers?.soundPoints?.(), doors = view.garageSoundPoints?.();
      if (mowers) for (const row of mowers) soundMachines.push(row);
      if (doors) for (const row of doors) soundMachines.push(row);
      soundArgs.states = view.live?.peek?.() || soundStates; soundArgs.stale = view.live?.stale?.() ?? true;
      soundArgs.weather = view.weather; soundArgs.seconds = performance.now() / 1000;
      soundArgs.level = weatherLevel;
      view.sound.update(soundArgs);
    }
    yardGroup?.userData.water?.update(twin?.effects?.fixtures || [], performance.now() / 1000, {
      renderer: renderer3, camera, sun: timeLook?.sunClear ?? 3,
      sunDirection: sun.position.clone().sub(sun.target.position).normalize(),
      weather: view.weather, plan: view.plan, states: view.live?.peek?.() || {}, stale: view.live?.stale?.() ?? true,
    });
    yardGroup?.userData.grass?.update(performance.now() / 1000,view.weather,site.front_bearing_deg ?? 180,camera);
    const weatherNow = performance.now() / 1000;
    const surfaceWeather = hideWeatherFx ? neutralWeather() : view.weather;
    const roofState = roofWater.update(surfaceWeather, weatherNow);
    weatherSurface.update(surfaceWeather, weatherNow, roofState);
    // Retain weather consumers through previews and deferred exposure. The
    // exposure writer prepares exact edge reuse before the wet-field baker
    // can query the new cover; publishing it earlier builds a cold drip graph.
    if(!pendingStructureScopes.size && !pendingPostCover.size && !pendingHouseExposure && !pendingYardExposure
        && (precipitationPlan!==plan || precipitationRoofs!==twin?.roofSurfaces || precipitationCover!==twin?.skyCover)){
      seasonTouches.setPlan(plan,twin?.roofSurfaces,twin?.skyCover);
      precipitation.setPlan(plan,twin?.roofSurfaces,twin?.skyCover);precipitationPlan=plan;precipitationRoofs=twin?.roofSurfaces;precipitationCover=twin?.skyCover;
    }
    splashSunDirection.copy(sun.position).sub(sun.target.position).normalize();
    splashSunColour.copy(sun.color).multiplyScalar(sun.intensity);
    precipitation.update(performance.now()/1000,view.weather,camera,{target:controls.target,bearing:site.front_bearing_deg ?? 180,
      level:weatherLevel,unlit:hideWeatherFx || orthoEditing,colour:timeLook?.skyColor,
      light:leafLight(),sunDirection:splashSunDirection,sunColour:splashSunColour,
      sunVisibility:timeLook?.sunClear>0?sunDiscVisibility(view.weather,timeLook.sun/timeLook.sunClear):0});
    // Eave runoff follows the roof's own drying ladder (roof_water.js), so the
    // streams thin to drips and stop as the roof drains after the rain.
    runoff.flow=eaveRunoff(roofState);runoff.wet=roofState.wet;
    if(!pendingStructureScopes.size && (eavePlan!==plan||eaveRoofs!==twin?.roofSurfaces||eaveGutters!==twin?.gutters)){
      // Optional HA absence and a dry neutral editor allocate no water mesh.
      // Once rain needs it, build once for this immutable roof snapshot.
      if(runoff.flow>.002&&runoff.wet>0){eaves.setPlan(plan,twin?.roofSurfaces,kit,twin?.gutters);eavePlan=plan;eaveRoofs=twin?.roofSurfaces;eaveGutters=twin?.gutters;}
      else if(eavePlan){eaves.setPlan({});eavePlan=null;eaveRoofs=null;eaveGutters=null;}
    }
    eaves.update(runoff,performance.now()/1000,{camera,target:controls.target,
      level:weatherLevel,unlit:hideWeatherFx,neutral:view.weather?.neutral,
      fog:weatherExtinction(view.weather),light:leafLight(),lamps:eaveLamps,
      viewportHeight:renderer3.domElement.height||el.clientHeight||720});
    const touchEnabled=(!editor||state.liveWeather)&&!hideWeatherFx&&state.view==='ext'&&(!view.levels||weatherLevel==='house');
    const sunDir=sun.position.clone().sub(sun.target.position).normalize().toArray();
    const sunAltDeg=Math.asin(Math.max(-1,Math.min(1,sunDir[1])))*180/Math.PI;
    neighbourhood?.updateBirds(birdSeconds,view.weather,sunAltDeg,!editor&&!hideWeatherFx,view.season?.presence===0&&!view.season?.neutral);
    seasonTouches.update(performance.now()/1000,view.season,view.weather,camera,{target:controls.target,plants:yardGroup,
      date:clockNow(),sunAltDeg,enabled:touchEnabled,lawn:yardGroup?.userData.grass?.growsGrass ?? false,bearing:site.front_bearing_deg ?? 180,
      light:leafLight()});
    post?.setSun({sunDir,sunAltDeg,enabled:touchEnabled,transmittance:1-weatherHaze(view.weather)});
    view.live?.draw();
    twin?.updateGhosts();
    // Viewer level masks are static buffer ranges: apply them on visibility
    // changes/rebuilds. Only editor helpers need discovery after each draw.
    if (editor) pieceVisibility.enforce(scene);
    if (state.unlit) {
      unlit.apply(twin?.root);
      // Skip the entire shadow pass, including an invalidation from a rebuild.
      renderer3.shadowMap.needsUpdate = false; sun.shadow.needsUpdate = false;
    } else if (isWireframe || isClay) {
      applyActiveMode(twin?.root);
      if (isWireframe) {
        renderer3.shadowMap.needsUpdate = false; sun.shadow.needsUpdate = false;
      }
    }
    renderer3.info.reset();
    startEnvironmentFrame(scene);
    plantWind.update(performance.now()/1000,view.weather,site.front_bearing_deg ?? 180);
    seasons.update(view.season);
    // three recomputes every object's world matrix at the start of each render
    // call; a frame makes five or more (mirror, AO, beauty, transparent, shadow
    // faces) and nothing moves between them. Owner trace 2026-11-20: 13% of the
    // frame. Compute once here; the passes reuse it.
    const matrixAuto = scene.matrixWorldAutoUpdate;
    const background = scene.background, skyVisible = sky.object.visible;
    const shadowEnabled = renderer3.shadowMap.enabled, cameraLayers = camera.layers.mask;
    const grassMesh = yardGroup?.userData.grass?.mesh || null, grassVisible = grassMesh?.visible;
    const hiddenDistantGround = [];
    let picture;
    try {
      view.panelTest?.beforeDraw();
      scene.updateMatrixWorld();
      scene.matrixWorldAutoUpdate = false;
      neighbourhood?.setWireframe(isWireframe || isClay);
      // Cube skyboxes and eye-centred celestial meshes assume perspective.
      // Use the cached, tone-mapped horizon radiance for the view direction
      // (sampled once per lighting/time change in applyTimeLook), with no
      // sky draw or new program. Keep the viewer's sky intact between frames.
      if (isWireframe) {
        scene.background = wireframeBackground;
        sky.object.visible = false;
        renderer3.shadowMap.enabled = false;
        // Skip decorative sub-pixel grass blades so the terrain grid and house wireframe stay legible.
        if (grassMesh) grassMesh.visible = false;
        // Skip the distant continuation disc so its long diagonals do not cross the wireframe view.
        for (const child of yardGroup?.children || []) {
          if (child.userData?.distantGround && child.visible) {
            hiddenDistantGround.push(child);
            child.visible = false;
          }
        }
      } else if (orthoEditing && !state.unlit) {
        scene.background = orthoBackgrounds[view.orthoName()] || orthoBackgrounds.front;
        sky.object.visible = false;
      }
      // The pool's mirror image belongs to this frame's camera.
      if (!noPost && !isClay && !orthoEditing) {
        const background=scene.background;
        try {scene.background=sky.cube;reflections.mirror(camera);}
        finally {scene.background=background;}
      }
      post?.setCamera(camera);
      // Count only the beauty pass: AO depth and fullscreen draws are extra work,
      // not extra house geometry. createPost snapshots the RenderPass counters.
      if (isLitWire) {
        const showOverlays = !state.gameView;
        if (showOverlays) camera.layers.disable(EDITOR_LAYER);
        if (post) picture = post.render({ captureDepth: true });
        else {
          renderer3.render(scene, camera);
          picture = { calls: renderer3.info.render.calls, triangles: renderer3.info.render.triangles };
        }
        const autoClear = renderer3.autoClear;
        const hiddenExtras = [];
        try {
          renderer3.setRenderTarget(null);
          renderer3.autoClear = false;
          renderer3.shadowMap.enabled = false;
          if (post) post.blitDepth();
          scene.background = null;
          sky.object.visible = false;
          for (const child of scene.children) {
            if (child === twin?.root || child === yardGroup || child.isLight || !child.visible) continue;
            hiddenExtras.push(child); child.visible = false;
          }
          if (grassMesh) grassMesh.visible = false;
          applyModeToRoots(twin?.root, 'litwire');
          const beforeWire = { calls: renderer3.info.render.calls, triangles: renderer3.info.render.triangles };
          renderer3.render(scene, camera);
          picture = {
            calls: picture.calls + (renderer3.info.render.calls - beforeWire.calls),
            triangles: picture.triangles + (renderer3.info.render.triangles - beforeWire.triangles),
          };
          modeMaterials.restore();
          if (grassMesh) grassMesh.visible = grassVisible;
          for (const child of hiddenExtras) child.visible = true;
          hiddenExtras.length = 0;
          if (showOverlays) {
            camera.layers.set(EDITOR_LAYER);
            const beforeOverlay = { calls: renderer3.info.render.calls, triangles: renderer3.info.render.triangles };
            renderer3.render(scene, camera);
            picture = {
              calls: picture.calls + (renderer3.info.render.calls - beforeOverlay.calls),
              triangles: picture.triangles + (renderer3.info.render.triangles - beforeOverlay.triangles),
            };
          }
        } finally {
          modeMaterials.restore();
          for (const child of hiddenExtras) child.visible = true;
          renderer3.autoClear = autoClear;
        }
      } else if (post && !noPost) picture = post.render({ disableClouds: isClay });
      else {
        renderer3.render(scene, camera);
        picture = { calls: renderer3.info.render.calls, triangles: renderer3.info.render.triangles };
      }
      // Editor transform gizmo renders in a final pass straight to the screen after
      // the composer/OutputPass and any lit-wire overlay, so no post pass (wet
      // reflections, GTAO, clouds, light shafts, bloom) can overwrite it.
      if (!state.gameView && scene.children.some(o => o.visible && o.layers.isEnabled(GIZMO_LAYER))) {
        const savedTarget = [renderer3.getRenderTarget(), renderer3.getActiveCubeFace(), renderer3.getActiveMipmapLevel()];
        const savedAutoClear = renderer3.autoClear;
        const savedBg = scene.background;
        const savedFog = scene.fog;
        const savedShadow = renderer3.shadowMap.enabled;
        try {
          renderer3.setRenderTarget(null);
          renderer3.autoClear = false;
          renderer3.shadowMap.enabled = false;
          renderer3.clearDepth();
          scene.background = null;
          scene.fog = null;
          camera.layers.set(GIZMO_LAYER);
          const beforeGizmo = { calls: renderer3.info.render.calls, triangles: renderer3.info.render.triangles };
          renderer3.render(scene, camera);
          picture = {
            calls: picture.calls + (renderer3.info.render.calls - beforeGizmo.calls),
            triangles: picture.triangles + (renderer3.info.render.triangles - beforeGizmo.triangles),
          };
        } finally {
          camera.layers.mask = cameraLayers;
          scene.background = savedBg;
          scene.fog = savedFog;
          renderer3.shadowMap.enabled = savedShadow;
          renderer3.autoClear = savedAutoClear;
          renderer3.setRenderTarget(...savedTarget);
        }
      }
    } catch (error) {
      if (bakedViewer?.displayed) bakedViewer.fail(error);
      throw error;
    } finally {
      view.panelTest?.afterDraw();
      scene.matrixWorldAutoUpdate = matrixAuto;
      if (grassMesh) grassMesh.visible = grassVisible;
      for (const child of hiddenDistantGround) child.visible = true;
      camera.layers.mask = cameraLayers;
      renderer3.shadowMap.enabled = shadowEnabled;
      scene.background = background; sky.object.visible = skyVisible;
    }
    lastStats = { drawCalls: picture.calls, triangles: picture.triangles, tier: reportedTier, fps };
    drawnFrames++;
    for (const wait of frameWaits) if (drawnFrames >= wait.at) {
      frameWaits.delete(wait);
      queueMicrotask(wait.fn);
    }
    if (editFrames.size) {
      let meshes = 0;
      twin?.root.traverse(object => { if (object.isMesh) ++meshes; });
      const stats = { meshes, draw_calls: lastStats.drawCalls, triangles: lastStats.triangles };
      const waiting = [...editFrames]; editFrames.clear();
      requestAnimationFrame(() => waiting.forEach(resolve => resolve(stats)));
    }
  }
  // Irradiance on a leaf card, scene-linear: hemisphere sky plus a little over half of
  // the sun and moon (a tumbling card faces them at random), over pi as for Lambert.
  const leafScratch = new THREE.Color(), leafIrradiance = [0,0,0];
  const splashSunDirection = new THREE.Vector3(), splashSunColour = new THREE.Color();
  function leafLight() {
    leafScratch.copy(ambient.color).multiplyScalar(ambient.intensity);
    leafScratch.r += (sun.color.r * sun.intensity + moon.color.r * moon.intensity) * .6;
    leafScratch.g += (sun.color.g * sun.intensity + moon.color.g * moon.intensity) * .6;
    leafScratch.b += (sun.color.b * sun.intensity + moon.color.b * moon.intensity) * .6;
    leafIrradiance[0]=leafScratch.r/Math.PI;leafIrradiance[1]=leafScratch.g/Math.PI;leafIrradiance[2]=leafScratch.b/Math.PI;
    return leafIrradiance;
  }
  function resize() {
    const width = Math.max(1, el.clientWidth), height = Math.max(1, el.clientHeight);
    renderer3.setSize(width, height);
    post?.setSize(width, height, renderer3.getPixelRatio());
    perspective.aspect = width / height; perspective.updateProjectionMatrix();
    orthographic.left = -orthographic.top * width / height; orthographic.right = -orthographic.left;
    orthographic.updateProjectionMatrix();
    render();
  }
  const observer = new ResizeObserver(resize); observer.observe(el);
  let renderingPaused = false;
  const frameTiming = new Set(), timingState = { busy: false, visible: true };
  const loadingStatus = bakeLoadingStatus(document.getElementById('twin-controls'));
  const retiredViewing = new Set();
  function retireViewing() {
    const release = viewing?.dispose({deferMaterials:true});
    viewing = null;
    if (!release) return;
    retiredViewing.add(release);
    return () => { if (retiredViewing.delete(release)) release(); };
  }
  async function warmViewing() {
    const current = viewing, look = programLook();
    if (await current?.warm() && current === viewing && look === programLook()) firstHiddenLook = {viewing, look};
  }
  const lightingHandover = !editor && !kit.bakeOnly ? createBakeExpectation(bakes && bakedLightExpected, {
    lampsWhileLoading: tier === 'low',
    hold: programQueue ? holdShaderPicture : undefined,
    restoreHidden() {
      if (programQueue && firstPictureReady && !initialHiddenReady()) return warmViewing();
    },
    status(waiting) {
      if (!wantsBaked) loadingStatus(waiting);
      if (!waiting) view.bake?.showStatus?.();
    },
  }) : null;
  const view = {
    bakedLighting: bakes ? lightingHandover : null,
    ...(wantsBaked && {
      renderTier: tier,
      refreshBaked(key) { return loadBakedViewer(key); },
      async bakedSourceKey() {
        const {viewSourceKey} = await import('./baked/source_key.js');
        return viewSourceKey(view);
      },
    }),
    get bakedViewer() { return bakedViewer; },
    lightingStatus,
    streetSettled() {
      return !neighbourhoodSwitch?.enabled || (!neighbourhoodSwitch.busy && neighbourhood?.settled === true);
    },
    lightingWaits() {
      const waits = [];
      for (const [code, blocked] of [
        ['house', !view.ready], ['first-picture', !firstPictureReady], ['compiling', !!compiling],
        ['rebuild', !!rebuildWork], ['plants', !!plantsPending], ['yard', !!view.yardSettling],
        ['house-settling', !!view.houseSettling], ['exposure', !!view.exposureSettling]]) {
        if (blocked) waits.push(code);
      }
      if (wantsBaked) {
        if (!['ready', 'partial'].includes(lightingStatus().state) || !bakedViewer?.settled()) waits.push('baked-light');
      } else {
        if (lightingHandover?.pending()) waits.push('handover');
        if (view.live?.lightingReady?.() === false) waits.push('live-lighting');
        if (['loading', 'waiting for plants', 'waiting for sign-in', 'waiting for the yard'].includes(lightingStatus().state)) waits.push('lighting');
      }
      return waits;
    },
    lightingSettled() { return view.lightingWaits().length === 0; },
    get houseRoot() { return twin?.root; },
    // The unattended bake owns the renderer until this view is disposed.
    holdDrawing() {
      drawingHeld = true;
      ++environmentEpoch;
      renderer3.setAnimationLoop(null);
      view.looping = false;
    },
    get renderingPaused() { return renderingPaused; },
    pauseRendering() { if (editor) renderingPaused = true; },
    resumeRendering() { renderingPaused = false; fpsFrames = 0; fpsSince = performance.now(); },
    onFrameTiming(fn) { frameTiming.add(fn); return () => frameTiming.delete(fn); },
    ready: false, scene, post, clouds, cloudShadow, weatherSurface, roofWater, precipitation, eaves, seasonTouches, emitterGain: post ? EMITTER_GAIN : 1, renderer: rendererName(renderer3.getContext()), renderer3, camera, controls, state, tier: reportedTier, get plantCards() {
      if (bakedHouse) return 'baked';
      if (!livePlantCards) return 'plain';
      let built = false;
      for (const material of yardGroup?.userData.materials?.values() || []) {
        if (material.userData.plantCardKind === 'live' && !material.userData.plantCardLive) return 'plain';
        if (material.userData.plantCardLive) built = true;
      }
      return built ? 'live' : 'live-pending';
    },
    groups: null, roomLights: [], plan, round, lighting, frameSteps: new Set(),
    get site() { return site; },
    weather:neutralWeather(), season:seasonState(clockNow(),resolveSite(site,clockNow()).lat,{}, {neutral:editor}), seasons,
    refreshWeather:()=>weatherPoll?.refresh(),
    weatherChanged:id=>weatherPoll?.changed(id),
    setWeatherPreview(name) { weatherPreview.set(name);resetPreviewIdle(); },
    setSeasonPreview(name) { seasonPreview.set(name);resetPreviewIdle(); },
    setLiveWeather(on) { state.liveWeather=!!on; updateTime(false,true); },
    setWeatherEntity(entity) {
      entity ||= null;
      if(weatherEntity===entity)return;
      weatherEntity=entity; weatherPoll?.refresh(); updateTime();
    },
    get nightBrightness() { return nightBrightness; },
    setNightBrightness(value, { persist = true, commit = false } = {}) {
      const next = clampNightBrightness(value);
      nightBrightness = persist ? writeNightBrightness(next) : next;
      applyTimeLook(false, false, !commit);
      applyLights();
      if (commit) reflections.request();
      render();
      el.dispatchEvent(new CustomEvent('twintimechange', { detail: state.time }));
      return nightBrightness;
    },
    previewYardLook(previewPlan) { restoreMode(); applyYardLook(yardGroup, previewPlan); applyWaterLook(yardGroup, previewPlan); render(); },
    kitchenStats(building=null,run=null,{visibleOnly=false}={}) { return kitchenStats(twin?.root,{building,run,tier,visibleOnly}); },
    plantStats() { const costs = yardGroup?.userData.plantCosts; costs?.update(camera, plantCostFrame); return costs?.stats() || {placed:0, hand:0, bed:0, drawnNow:0, near:0, far:0, triangles:0, draws:0}; },
    plantCostGroups() { const costs = yardGroup?.userData.plantCosts; costs?.update(camera, plantCostFrame); return costs?.groups(view.plan) || []; },
    grassStats() {
      const grass = yardGroup?.userData.grass;
      if (!grass?.animated || !grass.tiles?.length) return null;
      const drawn = grass.tiles.reduce((n, tile) => n + tile.count, 0);
      const placed = typeof grass.placedClumps === 'function' ? grass.placedClumps() : drawn;
      return {placed:placed * grass.bladesPerClump, drawnNow:drawn * grass.bladesPerClump,
        triangles:drawn * grass.trianglesPerClump, limited:false, tier};
    },
    grassDensityBudget() { return yardGroup?.userData.grass?.limited ? { limited: true, tier } : null; },
    hasGrassBlades() { const grass = yardGroup?.userData.grass; return grass ? grass.draws > 0 : undefined; },
    get stage() { return stageForPlan(plan); },
    get bakeStage() { return stageForPlan(view.bakePlan || plan, null, false); },
    get editor() { return editor; },
    lotGroundAt(caster) {
      if (!yardGroup || !plan.site?.lot?.length) return null;
      yardGroup.updateWorldMatrix(true,true);
      const ground=[];
      yardGroup.traverse(o=>{if(o.isMesh && o.userData.terrain && !o.userData.distantGround && visible(o))ground.push(o);});
      return caster.intersectObjects(ground,false).find(hit=>contains(plan.site.lot,[hit.point.x/FT,-hit.point.z/FT])) || null;
    },
    get neighbourhood() { return neighbourhood; },
    get neighbourhoodEnabled() { return neighbourhoodSwitch?.enabled || false; },
    get neighbourhoodBusy() { return neighbourhoodSwitch?.busy || false; },
    setNeighbourhoodEnabled(on) { return neighbourhoodSwitch?.setEnabled(on) || Promise.resolve(); },
    subscribeNeighbourhood(listener) { return neighbourhoodSwitch?.subscribe(listener) || (() => {}); },
    reloadNeighbourhood() { return neighbourhood?.reload(); },
    get timeHour() {
      if (state.time === 'scrub') return state.previewHour;
      if (state.time === 'day') return 12;
      if (state.time === 'night') return 23;
      const now = clockNow(), located = resolveSite(site, now);
      try {
        if (located.timezone) {
          const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {timeZone:located.timezone,
            hour:'2-digit', minute:'2-digit', hourCycle:'h23'}).formatToParts(now).map(p => [p.type,p.value]));
          return +parts.hour + +parts.minute/60;
        }
      } catch { /* Use the same longitude clock as previewDate. */ }
      const local = new Date(+now + located.lon/15*3600000);
      return local.getUTCHours() + local.getUTCMinutes()/60;
    },
    get exposureSettling() { return exposureJobs.size > 0 || !!pendingHouseExposure; },
    // Whether every lamp hung on a piece, in the buildings and the yard, stands in `nextPlan` exactly where it was
    // seated: compared to the last digit, with the piece under it. Reads only, and never the plan drawn now.
    lampsSeated(nextPlan) {
      return !nextPlan.buildings?.some(b => unseatedLamps(lampsOf(b.id), b)) && !yardLampsMoved(yardPlan || acceptedPlan, nextPlan);
    },
    // A plan that draws alike needs no settle, unless its last digits move such a lamp: false then, and the caller
    // settles it. Every other lamp is signed from the accepted plan itself, so the bake follows it at once, and the
    // Bake button asks again whether the drawn house is the saved one.
    acceptPlan(nextPlan) {
      if (!view.lampsSeated(nextPlan)) return false;
      plan = acceptedPlan = nextPlan; view.plan = nextPlan; wakeHeldModels();
      view.syncBake(); view.bake?.syncBlocked?.();
      return true;
    },
    get effects() { return twin?.effects; },
    viewingState() {
      return viewing?.snapshot() || {selected: state.view, pinned: state.view === 'ext' ? null : state.view, channels: []};
    },
    // Visualizations hide with the geometry they are tied to (user, 2026-11-13): a floor or a
    // building's roof counts as shown while it is more than half faded in.
    levelShown(key) { return !viewing || viewing.levelAlpha(key) > .5; },
    roofShown(id) { return !viewing || viewing.roofAlpha(id) > .5; },
    allowCeilingPlaneFallback(buildingId, pieceId, pick = {}) {
      const proxy = twin?.pickObjects.get(ownerKey(buildingId, pieceId, pick));
      if (proxy?.userData.partObjects?.some(({ object, group }) =>
        object.userData.part === 'ceiling' && partPickable(object, group, proxy))) return false;
      if (state.view !== 'ext' || visibleLevels !== null) return true;
      if (viewing) {
        if (viewing.roofAlpha(buildingId) < .5) return true;
        const b = plan.buildings.find(x => x.id === buildingId);
        const room = b?.rooms?.find(r => r.id === pieceId);
        const lv = room && b.levels?.find(l => l.id === room.level);
        if (lv && b.levels.some(l => l.elevation > lv.elevation + 1e-4 && viewing.levelAlpha(`${buildingId}:${l.id}`) < .5)) return true;
      }
      return false;
    },
    get site() { return site; },
    get materialManifest() { return manifest(kit); },
    get kitMaterials() { return kit.materials; },
    get lookReadIncomplete() { return lookReadIncomplete; },
    refreshLooks(options) { return requestLooks(plan, options); },
    async refreshPlants() {
      while (rebuildWork) await rebuildWork;
      if (disposed || !twin) return;
      if (usesLooks) await updateDisplayedLooks();
      if (disposed || yardGroup?.userData.yardKey === yardKey(plan, kit, tier, { viewing: !editor, stage:stageForPlan(plan), looks:twin.looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse })) return;
      if (usesLooks) void requestLooks(plan);
      deferYard(plan, revision);
      if (editor) bakeWaiting = bakes;
      else if (!view.bake) startBake();
    },
    async refreshMaterials(ids) {
      while (rebuildWork) await rebuildWork;
      if (disposed || !twin) return;
      const known = manifest(kit), caches = [twin.materials, yardGroup?.userData.materials].filter(Boolean);
      const allMaterials = expandKeepMaterials(caches.flatMap(cache => [...cache.values()]));
      const changed = [...allMaterials]
        .filter(m => ids.includes(m.userData.materialId) && !currentMaterial(m, known));
      // Vegetation is geometry. Reuse the watcher's existing rebuild path when
      // the lawn's switch changes, before acknowledging its new revision.
      if (TIERS[tier].lawnBlades && yardGroup?.userData.grass && changed.some(m =>
        m.userData.materialRole === 'lawn' && grassLawn({ materials: { lawn: m.userData.materialRef }, manifest: known })
          !== yardGroup.userData.grass.growsGrass)) {
        await view.rebuild(plan); return;
      }
      // A deleted catalogue entry needs fallback geometry. Refresh surviving ids
      // first so one missing record cannot abort the rest of this batch.
      const needsRebuild = changed.some(m => !known[m.userData.materialId]);
      const materials = changed.filter(m => known[m.userData.materialId]);
      if (!materials.length) {
        if (needsRebuild) await view.rebuild(plan);
        else if (usesLooks) await updateDisplayedLooks();
        return;
      }
      for (const m of materials) if (!m.userData.materialRef
        || m.userData.alphaMode !== alphaModeOf(known[m.userData.materialId], m.userData.materialRef)) {
        console.warn('Material refresh requires a geometry rebuild:', m.userData.materialId, 'missing reference or changed alpha/cutout pattern or mode');
        await view.rebuild(plan); return;
      }
      // random_offset lives in surface geometry (offsetSurfaceUvs), so turning it on or
      // off regenerates the buildings and yard parts that use the material.
      if (materials.some(m => !!known[m.userData.materialId]?.params?.random_offset !== !!m.userData.randomOffset)) {
        await view.rebuild(plan); return;
      }
      const materialIdOf = m => m?.userData?.materialId || m?.userData?.sourceMaterialId;
      const syncStyled = (source, target, targetIds = ids) => {
        if (Array.isArray(source)) { source.forEach((m, i) => syncStyled(m, target?.[i], targetIds)); return; }
        if (!source || !target || !targetIds.includes(materialIdOf(source))) return;
        copyMaterialParams(source, target);
        if (source.userData.waterSurface) { target.transparent = true; target.depthWrite = false; }
        if (target.userData.selectionTint !== undefined) target.color.lerp(new THREE.Color(target.userData.selectionTint), .32);
      };
      const sync = source => {
        if (disposed) return;
        if(source.name==='lawn')syncStage(plan);
        const id = materialIdOf(source);
        const matchIds = id ? [id] : ids;
        reflections.request();
        if (!sourceMaterialOf(source)) view.prepareViewingMaterial(source);
        for (const [object, original] of faded) syncStyled(original, fadeCopies.get(object), matchIds);
        focusStyle.syncMaterials((s, t) => syncStyled(s, t, matchIds));
        for (const [object, original] of selectedMaterials) syncStyled(original, object.material, matchIds);
        if (programQueue) {
          firstHiddenLook = null;
          shaderLookChanged();
          view.bakedLighting?.materialsChanged();
        }
        if (id) view.bake?.refreshMaterials([id]);
        render();
      };
      const bindMaterial = material => {
        if (materialBindings.has(material)) return;
        const onChanged = () => sync(material);
        const release = () => {
          material.removeEventListener('materialparamschange', onChanged);
          material.removeEventListener('dispose', release);
          materialBindings.delete(material);
        };
        material.addEventListener('materialparamschange', onChanged);
        material.addEventListener('dispose', release);
        materialBindings.set(material, release);
      };
      const derivedMaterials = [...allMaterials].filter(m => {
        for (let dep = sourceMaterialOf(m); dep; dep = sourceMaterialOf(dep))
          if (materials.includes(dep)) return true;
        return false;
      });
      derivedMaterials.forEach(bindMaterial);
      const prevKeys = new Map(materials.map(m => [m, m.userData.materialKey]));
      for (const material of materials) {
        bindMaterial(material);
        applyMaterialParams(material, known[material.userData.materialId], material.userData.materialRef,
          material.userData.materialRole || material.name, tier);
        sync(material);
      }
      // Revision-bearing slot/yard cache keys must follow the retained instance.
      for (const cache of caches) for (const [key, material] of [...cache]) {
        if (materials.includes(material) && key.startsWith('["m",')) {
          const parts = JSON.parse(key); parts[2] = material.userData.materialRevision;
          cache.delete(key); cache.set(JSON.stringify(parts), material);
        } else {
          const dep = sourceMaterialOf(material), prevKey = dep && prevKeys.get(dep);
          if (prevKey && dep.userData.materialKey && prevKey !== dep.userData.materialKey && key.endsWith(':' + prevKey)) {
            cache.delete(key); cache.set(key.slice(0, -prevKey.length) + dep.userData.materialKey, material);
          }
        }
      }
      // A deferred yard still holds the previous plan and looks until adoption.
      if (yardGroup && (!usesLooks || !view.yardSettling)) Object.assign(yardGroup.userData, { yardKey: yardKey(plan, kit, tier, { viewing: !editor, stage:stageForPlan(plan), looks:twin.looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse }),
        yardMaterialKey: yardMaterialKey(plan, kit, tier), yardPartKeys: yardPartKeys(plan, kit, tier, { viewing: !editor, stage:stageForPlan(plan), looks:twin.looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse }) });
      view.bake?.materialsChanged([...new Set(materials.map(m => m.userData.materialId))]);
      await Promise.all(materials.map(m => m.userData.ready));
      materials.forEach(sync);
      if (needsRebuild) await view.rebuild(plan);
      else {
        if (usesLooks) await updateDisplayedLooks();
        if (wantsBaked) void loadBakedViewer();
      }
    },
    get roofSurfaces() { return twin?.roofSurfaces; },
    render,
    reflectionsChanged: reason => reason === 'lamp' ? reflections.requestLamp() : reflections.request(),
    setHiddenPieces(ids, kinds) {
      if (!editor) return;
      pieceVisibility.set(ids, kinds);
      pieceVisibility.apply(scene);
      bakedViewer?.viewChanged();
      invalidateSelectionBounds();
      sun.shadow.needsUpdate = true; reflections.request(); render();
    },
    isPieceHidden: candidate => pieceVisibility?.hidden(candidate) || false,
    // A warm-up for a change not yet on screen: the picture keeps drawing.
    compileBehind: options => programQueue
      ? queuePrograms(scene, {...options, passes:true})
      : compileFor ? compileBehind(scene, camera, null, options && { ...options, allLinks:true }) : null,
    warmViewerObjects: programQueue ? warmViewerObjects : null,
    shaderLookChanged: programQueue ? shaderLookChanged : null,
    programLook: programQueue ? programLook : null,
    firstPictureReady: () => firstPictureReady,
    initialHiddenReady,
    afterDrawnFrames: programQueue ? (count, fn) => {
      const wait = {at:drawnFrames + count, fn};
      frameWaits.add(wait);
      return () => frameWaits.delete(wait);
    } : null,
    // Detached model stand-ins never enter a frame. Warm them for this scene's
    // lights/post target (or an explicit renderTarget/targetScene such as null for
    // screen-space gizmos) without the live-scene render hold in compileAsync.
    compileModelMaterials(target, options) {
      if (!programQueue) return compileFor
        ? compileBehind(target, camera, options?.targetScene !== undefined ? options.targetScene : scene, options)
        : null;
      const earliest = drawnFrames + (options?.alternate ? 2 : 0);
      return queuePrograms(target, {priority:ProgramPriority.model, ...options,
        eligible: options?.alternate ? () => drawnFrames >= earliest : undefined});
    },
    prepareViewingMaterial(source, material) { if (material) viewing?.adopt(source, material); else viewing?.refresh(source); },
    prepareModelMaterial(source, material) {
      viewing?.adopt(source, material, {parameters:false});
      bakedViewer?.modelsChanged();
    },
    modelMaterial(mesh) {
      return faded.get(mesh) || focusStyle.baseMaterial(mesh) || selectedMaterials.get(mesh)
        || modeMaterials.sourceOf(mesh) || unlit.sourceOf(mesh) || mesh.material;
    },
    replaceModelMaterial(mesh, expected, material) {
      if (faded.has(mesh)) {
        if (faded.get(mesh) !== expected) return false;
        faded.set(mesh, material); return true;
      }
      if (selectedMaterials.has(mesh)) {
        if (selectedMaterials.get(mesh) !== expected) return false;
        selectedMaterials.set(mesh, material); return true;
      }
      if (focusStyle.baseMaterial(mesh)) {
        if (!focusStyle.replaceMaterial(mesh, expected, material)) return false;
        applyActiveMode(mesh);
        return true;
      }
      if (modeMaterials.sourceOf(mesh)) return modeMaterials.replaceSource(mesh, expected, material);
      if (unlit.sourceOf(mesh)) return unlit.replaceSource(mesh, expected, material);
      if (mesh.material !== expected) return false;
      mesh.material = material; return true;
    },
    cameraKind() { return camera.isOrthographicCamera ? `orthographic-${view.orthoName() || 'top'}` : 'perspective'; },
    orthoName() { return camera.isOrthographicCamera && state.camera.startsWith('ortho-') ? state.camera.slice(6) : null; },
    saveView() {
      return { ...poseOf(), perspectivePose, lastOrtho, perspectiveControls: perspectiveControls && { ...perspectiveControls },
        state: { ...state }, navigation: view.levels?.save(), navigationTilt: view.levels?.tilt(), levels: visibleLevels && [...visibleLevels],
        faint: [...new Set([...faded.keys()].map(o => { for (let p = o; p; p = p.parent) if (p.userData.levelKey) return p.userData.levelKey; }).filter(Boolean))] };
    },
    restoreView(saved, {keepCard = false} = {}) {
      view.cancelCameraMotion?.();
      if (saved.navigation && view.levels) {
        if (view.levels.restore(saved.navigation, {keepCard}) === false) return false;
      }
      else { view.setView(saved.state.view); view.showLevels(saved.levels, { faint: saved.faint }); }
      if (keepCard) view.levels?.setTilt(saved.navigationTilt || 0);
      // Mode and Game view are device preferences, not part of a saved view.
      Object.assign(state, saved.state, { unlit: state.unlit, viewMode: state.viewMode, gameView: state.gameView });
      state.weatherPreview=weatherPreview.get()?.preview || null;
      state.seasonPreview=seasonPreview.get();
      // Restoring a camera is a framing change, not an outward zoom gesture.
      viewing?.rebasePin();
      restorePose({ ...saved, name: saved.state.camera });
      perspectivePose = saved.perspectivePose; lastOrtho = saved.lastOrtho || lastOrtho;
      perspectiveControls = saved.perspectiveControls || perspectiveControls;
      render();
    },
    screenOfFloor: projectFloor,
    levelFocusMembers(building, level) {
      const ids = new Set([level]);
      twin?.groups.levels[`${building}:${level}`]?.traverse(object => {
        if (object.userData.pieceId && !['porch_post','porch_stair','porch_door','porch_fireplace'].includes(object.userData.kind)) ids.add(object.userData.pieceId);
        for (const range of object.userData.snapRanges || object.geometry?.userData.snapRanges || [])
          if (range.buildingId === building && !['porch_post','porch_stair','porch_door','porch_fireplace'].includes(range.kind)) ids.add(range.pieceId);
      });
      const b=plan.buildings.find(b=>b.id===building);
      for (const post of [...porchPosts(b || {}), ...porchStairs(b || {}), ...porchDoors(b || {}), ...porchFireplaces(b || {})]) if ((b.rooms?.find(r=>r.id===post.porchId)?.level || post.porch.level || b.levels?.[0]?.id) === level) ids.add(post.id);
      return [...ids];
    },
    selectionFloor() { const room = selectedFrame(); return room ? `${room.building}:${room.level}` : editableLevel || state.view; },
    interactionFloor() { const room = selectionStyle?.room; return room ? `${room.building}:${room.level}` : state.view; },
    isInSelectionFocus(candidate) {
      const room = selectionStyle?.room;
      return !room || (candidate.buildingId ?? candidate.building) === room.building && (room.allowed.includes(candidate.pieceId ?? candidate.id) || room.allowed.includes(candidate.parentPieceId ?? candidate.porchId));
    },
    selectionBounds() { return projectSelectionBoxes(currentSelectionBoxes({ fresh: true }).list, camera, renderer3.domElement.getBoundingClientRect()); },
    selectionWorldBounds() { return currentSelectionBoxes().list.map(row => ({ ...row, box: row.box.clone() })); },
    get selectionBoundsRevision() { return selectionBoundsRevision; },
    refreshSelection() {
      invalidateSelectionBounds();
      if (selectionStyle) paintSelection();
    },
    previewSelectionBox(id, spec = null) {
      if (!id) {
        let restored = false;
        for (const line of selectionLines) {
          if (line.userData.groupBase) {
            const base = line.userData.groupBase;
            line.matrix.copy(base.matrix); line.matrixAutoUpdate = base.auto;
            if (base.box) line.box.copy(base.box);
            delete line.userData.groupBase; restored = true;
          }
          if (line instanceof THREE.Box3Helper && line.userData.baseBox) {
            line.box.copy(line.userData.baseBox);
            delete line.userData.baseBox;
            restored = true;
          }
        }
        if (restored) render();
        return;
      }
      const helper = selectionLines.find(l => l instanceof THREE.Box3Helper && !l.userData.isHover && l.userData.pieceId === id && !l.userData.buildingId);
      if (!helper) return;
      helper.userData.baseBox ||= helper.box.clone();
      if (spec?.delta && !helper.userData.fallbackBox) {
        helper.box.copy(helper.userData.baseBox).translate(new THREE.Vector3(...spec.delta));
      } else if (spec?.box) {
        helper.box.copy(spec.box);
      }
      render();
    },
    previewSelectionGroup(specs) {
      const members = new Map(specs.map(r => [JSON.stringify([r.buildingId ?? null, r.pieceId]), r.matrix]));
      for (const line of selectionLines) {
        const matrix = members.get(JSON.stringify([line.userData.buildingId ?? null, line.userData.pieceId]));
        if (line.userData.isHover || !matrix) continue;
        if (!line.userData.groupBase) {
          line.updateWorldMatrix(true, false);
          line.userData.groupBase = { matrix: line.matrix.clone(), world: line.matrixWorld.clone(), auto: line.matrixAutoUpdate,
            ...(line instanceof THREE.Box3Helper ? { box: line.box.clone() } : {}) };
        }
        const base = line.userData.groupBase;
        if (base.box) line.box.copy(base.box).applyMatrix4(matrix);
        else {
          line.matrixAutoUpdate = false;
          line.matrix.copy(line.parent.matrixWorld).invert().multiply(matrix).multiply(base.world);
          line.matrixWorldNeedsUpdate = true;
        }
      }
      if (!view.looping || renderingPaused) render();
    },
    setSelection(value) {
      const sameMaterials = selectionStyle && JSON.stringify([selectionStyle.selected, selectionStyle.members, selectionStyle.room])
        === JSON.stringify([value.selected, value.members, value.room]);
      selectionStyle = value;
      if (sameMaterials) paintHover();
      else paintSelection();
      return value.room ? [...(twin?.pieceBounds.values() || [])].filter(({ data }) =>
        data.buildingId !== value.room.building || !value.room.allowed.includes(data.pieceId) && !value.room.allowed.includes(data.parentPieceId)).length : 0;
    },
    async setEditableLevel(key) {
      if (key === editableLevel) return;
      editableLevel = key;
    },
    floorAt(clientX, clientY, key, height = 0) {
      const frame = floorFrame(key); if (!frame) return null;
      const r = renderer3.domElement.getBoundingClientRect();
      camera.updateMatrixWorld(true);
      raycaster.setFromCamera(new THREE.Vector2((clientX - r.left) / r.width * 2 - 1, 1 - (clientY - r.top) / r.height * 2), camera);
      const point = raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -(frame.elevation + height) * FT), new THREE.Vector3());
      if (!point) return null;
      const b = frame.building, a = -(b.rotation || 0) * Math.PI / 180;
      const x = point.x / FT - (b.position?.[0] || 0), y = -point.z / FT - (b.position?.[1] || 0);
      return [Math.cos(a) * x - Math.sin(a) * y, Math.sin(a) * x + Math.cos(a) * y];
    },
    // Production camera placement (the editor's Check focus uses it); tests
    // read it back through cameraState().
    setCameraState({ position, target }) {
      cameraMoved = true; camera.position.fromArray(position); controls.target.fromArray(target); controls.update(); render();
    },
    // The Top camera in perspective, straight above the focused room or floor.
    setTopCamera(key) {
      view.setCamera('top');
      const frame = floorFrame(key); if (!frame) return;
      const focus = floorFocus(frame), height = Math.max(20, focus.span * 1.6);
      camera.position.set(focus.x * FT, (frame.elevation + height) * FT, -(focus.y - 0.01) * FT);
      controls.target.set(focus.x * FT, frame.elevation * FT, -focus.y * FT); controls.update(); render();
    },
    setPlanCamera(key) {
      const frame = floorFrame(key); if (!frame) return;
      const focus = floorFocus(frame);
      orthographic.up.set(0, 1, 0); useCamera(orthographic);
      state.camera = 'top';
      orthographic.top = Math.max(20, focus.span * 0.72) * FT; orthographic.bottom = -orthographic.top;
      orthographic.zoom = 1;
      orthographic.near = .1; orthographic.far = 1000;
      camera.position.set(focus.x * FT, (frame.elevation + 250) * FT, -focus.y * FT);
      controls.target.set(focus.x * FT, frame.elevation * FT, -focus.y * FT);
      controls.enableRotate = false; controls.update(); resize();
    },
    // `skip` names piece kinds the ray passes through (the opening tools look
    // through a porch's or a room's pick box for the wall behind it).
    pickAll(clientX, clientY, options = {}) {
      const { hits, waterHits } = pickIntersections(clientX, clientY, options), seen = new Set();
      const ordered = [...hits];
      for (const hit of waterHits) { const i=ordered.findIndex(h=>h.distance>hit.distance); ordered.splice(i<0?ordered.length:i,0,hit); }
      return ordered.flatMap(hit => {
        const { kind, pieceId, parentPieceId, buildingId = null, part, bedId, bedPlantKey } = hit.object.userData;
        const key = JSON.stringify([buildingId, kind, parentPieceId, pieceId]); if (seen.has(key)) return [];
        seen.add(key);
        let level = null;
        for (let p = hit.object; p; p = p.parent) if (p.userData.levelKey) { level = p.userData.levelKey.slice(buildingId.length + 1); break; }
        return [{ kind, id: pieceId, building: buildingId, pieceId, buildingId, level, distance: hit.distance, part, ...(parentPieceId ? {parentPieceId} : {}), ...(bedId ? {bedId, key: bedPlantKey, bedPlantKey} : {}), point: hit.point.toArray() }];
      });
    },
    pick(clientX, clientY, { skip = [], skipIds = [], water = false } = {}) {
      const { hits, waterHits } = pickIntersections(clientX, clientY, { skip, skipIds, water });
      const wall = ['top', 'ortho-top'].includes(state.camera) && hits[0]?.object.userData.kind !== 'roof'
        && hits.find(h => h.object.userData.kind === 'wall');
      const post = hits.find(h => ['porch_post','porch_stair','porch_door','porch_fireplace','room_fireplace','run'].includes(h.object.userData.kind));
      let hit = wall && (!post || wall.distance <= hits[0].distance) ? wall : hits[0];
      if (waterHits[0] && (!hit || waterHits[0].distance < hit.distance)) {
        const water = waterHits[0], { kind, pieceId, part } = water.object.userData;
        return { kind, id: pieceId, pieceId, part, point: water.point.toArray() };
      }
      if (!hit) return null;
      let cachedParent = null;
      const syncParent = parent => {
        if (parent === cachedParent) return;
        cachedParent = parent;
        pickInv.copy(parent.matrixWorld).invert();
        pickLocalRay.copy(raycaster.ray).applyMatrix4(pickInv);
      };
      const slabFromBelow = roomHit => {
        if (roomHit.object.userData.kind !== 'room' || raycaster.ray.direction.y <= 0) return false;
        const { buildingId, pieceId } = roomHit.object.userData;
        const bounds = twin.pieceBounds.get(`${buildingId}:${pieceId}`);
        const parent = roomHit.object.parent;
        if (!bounds || !parent) return false;
        syncParent(parent);
        const pt = pickLocalPt.copy(roomHit.point).applyMatrix4(pickInv);
        if (Math.abs(pt.y - bounds.box.min.y) > .05) return false;
        const b = plan.buildings.find(x => x.id === buildingId);
        if (!b?.stairs?.length) return true;
        const room = b.rooms?.find(r => r.id === pieceId);
        const lv = b.levels?.find(l => l.id === room?.level);
        return !(lv && stairHoles(b, lv).some(h => contains(h, [pt.x, -pt.z])));
      };
      const floorSlabDist = roomHit => {
        if (roomHit.object.userData.kind !== 'room' || raycaster.ray.direction.y >= 0) return Infinity;
        const { buildingId, pieceId } = roomHit.object.userData;
        const parent = roomHit.object.parent;
        if (!parent) return Infinity;
        const b = plan.buildings.find(x => x.id === buildingId);
        const room = b?.rooms?.find(r => r.id === pieceId);
        if (!room) return Infinity;
        const lv = b.levels?.find(l => l.id === room.level);
        if (!lv) return Infinity;
        const floorY = lv.elevation + (room.floor_offset_ft || 0);
        syncParent(parent);
        const pt = pickLocalPt.copy(roomHit.point).applyMatrix4(pickInv);
        if (pt.y <= floorY + .05) {
          if (b.stairs?.length && stairHoles(b, lv).some(h => contains(h, [pt.x, -pt.z]))) return Infinity;
          return roomHit.distance;
        }
        if (pickLocalRay.direction.y >= -1e-6) return Infinity;
        const t = (floorY - pickLocalRay.origin.y) / pickLocalRay.direction.y;
        if (t < 0) return Infinity;
        const px = pickLocalRay.origin.x + pickLocalRay.direction.x * t;
        const pz = pickLocalRay.origin.z + pickLocalRay.direction.z * t;
        if (room.polygon?.length >= 3 && !contains(room.polygon, [px, -pz])) return Infinity;
        if (b.stairs?.length && stairHoles(b, lv).some(h => contains(h, [px, -pz]))) return Infinity;
        const worldPt = pickLocalPt.set(px, floorY, pz).applyMatrix4(parent.matrixWorld);
        if (viewing && worldPt.y > viewing.cutAt(roomHit.object) + .02) return Infinity;
        return worldPt.distanceTo(raycaster.ray.origin);
      };
      const refineHit = (candidate, skipCeiling) => {
        const proxy = candidate.object;
        const parts = proxy.userData.partObjects;
        if (!parts?.length) return null;
        if (skipCeiling === undefined) skipCeiling = slabFromBelow(candidate);
        const partHits = [];
        for (const { object, group } of parts) {
          if (skipCeiling && object.userData.part === 'ceiling') continue;
          if (!partPickable(object, group, proxy)) continue;
          object.matrixWorld.multiplyMatrices(group.matrixWorld, object.matrix);
          object.raycast(raycaster, partHits);
        }
        if (!partHits.length) return null;
        if (partHits.length > 1) partHits.sort((a, b) => a.distance - b.distance);
        return partHits.find(h => !viewing || h.point.y <= viewing.cutAt(h.object) + .02) || null;
      };
      // Room boxes overlap across storeys and extend above sloped ceilings.
      // Rank room hits alongside nearer non-room occluders (walls, objects,
      // roofs, openings) by their exact drawn surfaces or solid slabs, never
      // an empty proxy side exit. Bound refinement by box entry distance.
      let exact = null;
      if (['room', 'roof', 'floor'].includes(hit.object.userData.kind)) {
        const seenRooms = new Set();
        const roomHits = hits.filter(h => h.object.userData.kind === 'room' && !seenRooms.has(h.object) && (seenRooms.add(h.object), true));
        if (roomHits.length) {
          const entryDistOf = roomHit => {
            const { buildingId, pieceId } = roomHit.object.userData;
            const bounds = twin.pieceBounds.get(`${buildingId}:${pieceId}`);
            const parent = roomHit.object.parent;
            if (!bounds || !parent) return 0;
            syncParent(parent);
            if (bounds.box.containsPoint(pickLocalRay.origin)) return 0;
            const hitPt = pickLocalRay.intersectBox(bounds.box, pickLocalPt);
            return hitPt ? Math.min(roomHit.distance, hitPt.applyMatrix4(parent.matrixWorld).distanceTo(raycaster.ray.origin)) : 0;
          };
          if (hit.object.userData.kind === 'room') {
            const firstOther = hits.find(h => h.object.userData.kind !== 'room') || null;
            let bestHit = firstOther, bestExact = null, bestDist = firstOther ? firstOther.distance : Infinity;
            let bestFloorPt = null;
            const ordered = roomHits.length === 1
              ? [{ roomHit: roomHits[0], entryDist: entryDistOf(roomHits[0]) }]
              : roomHits.map(roomHit => ({ roomHit, entryDist: entryDistOf(roomHit) })).sort((a, b) => a.entryDist - b.entryDist);
            for (const { roomHit, entryDist } of ordered) {
              if (entryDist > bestDist + 1e-4) break;
              const fromBelow = slabFromBelow(roomHit);
              const candExact = refineHit(roomHit, fromBelow);
              let candDist = Infinity, floorPt = null;
              if (candExact) candDist = candExact.distance;
              else if (fromBelow) candDist = roomHit.distance;
              else {
                const fDist = floorSlabDist(roomHit);
                if (fDist < Infinity) {
                  candDist = fDist;
                  if (fDist !== roomHit.distance) floorPt = pickLocalPt;
                }
              }
              if (candDist < bestDist - 1e-6) {
                bestHit = roomHit; bestExact = candExact; bestDist = candDist;
                bestFloorPt = floorPt ? pickFloorPt.copy(floorPt) : null;
              }
            }
            if (bestHit) {
              hit = bestFloorPt ? { ...bestHit, distance: bestDist, point: bestFloorPt.clone() } : bestHit;
              exact = bestExact;
            }
          } else {
            let bestDist = hit.distance;
            const ceilingRooms = roomHits.filter(h => h.object.userData.partObjects?.some(p => p.object.userData.part === 'ceiling'));
            if (ceilingRooms.length) {
              const ordered = ceilingRooms
                .map(roomHit => ({ roomHit, entryDist: entryDistOf(roomHit) }))
                .sort((a, b) => a.entryDist - b.entryDist);
              for (const { roomHit, entryDist } of ordered) {
                if (entryDist > bestDist + 1e-4) break;
                const otherExact = refineHit(roomHit);
                if (otherExact?.object.userData.part === 'ceiling' && otherExact.distance < bestDist - 1e-6) {
                  hit = roomHit; exact = otherExact; bestDist = otherExact.distance;
                }
              }
            }
          }
        }
      }
      const surface = hit.object.userData;
      const building = plan.buildings.find(b => b.id === surface.buildingId);
      const surfaceDist = exact ? exact.distance : hit.distance;
      // A proxy surrounds the wall/slab, so it can be slightly nearer than a
      // switch, window or item attached to that surface. Prefer its hosted hit.
      const hosted = hits.find(h => {
        const data = h.object.userData;
        if (data.buildingId !== surface.buildingId || Math.abs(h.distance - surfaceDist) >= FT) return false;
        const list = { opening: 'openings', anchor: 'anchors', light: 'anchors', item: 'items', fixture: 'items' }[data.kind];
        const piece = list && building?.[list]?.find(p => p.id === data.pieceId);
        if (!piece) return false;
        return surface.kind === 'wall' && (piece.wall || piece.host?.wall) === surface.pieceId
          || surface.kind === 'room' && (piece.host?.floor === surface.pieceId || piece.host?.ceiling === surface.pieceId)
          || surface.kind === 'roof' && piece.host?.roof === surface.pieceId;
      });
      if (hosted) { hit = hosted; exact = null; }
      // A single proxy still selects the whole object. Refine its hit against
      // the original part meshes, whose CPU geometry survives static batching.
      if (!exact && (hosted || hit.object.userData.kind !== 'room')) exact = refineHit(hit);
      const proxy = hit.object;
      if (exact) hit = exact;
      const { pieceId, parentPieceId, kind, buildingId, part, bedId, bedPlantKey } = hit.object.userData;
      let level = null;
      for (let p = proxy; p; p = p.parent) if (p.userData.levelKey) { level = p.userData.levelKey.slice(buildingId.length + 1); break; }
      return { kind, id: pieceId, building: buildingId, level, pieceId, buildingId, part, ...(parentPieceId ? {parentPieceId} : {}), ...(bedId ? {bedId, key: bedPlantKey, bedPlantKey} : {}), point: hit.point.toArray() };
    },
    worldBox(id, buildingId, pick = {}) {
      const box = pieceBox(id, buildingId, pick); if (!box) return null;
      return { min: [box.min.x / FT, -box.max.z / FT, box.min.y / FT], max: [box.max.x / FT, -box.min.z / FT, box.max.y / FT] };
    },
    showLevels(keys, { faint = [] } = {}) {
      if (!twin) return;
      restoreSelection();
      restoreFloors();
      visibleLevels = keys === null ? null : new Set(keys);
      pieceVisibility?.setLevels(visibleLevels);
      pieceVisibility?.apply(scene);
      bakedViewer?.viewChanged();
      for (const [key, group] of Object.entries(twin.groups.levels)) group.visible = !visibleLevels || visibleLevels.has(key);
      for (const key of faint) twin.groups.levels[key]?.traverse(object => {
        if (!object.material || object.layers.isEnabled(PICK_LAYER)) return;
        faded.set(object, object.material);
        const clone = m => {
          const next = cloneMaterial(m);
          // Only model clones have their transparent variants warmed. Surface
          // fades retain the earlier plain shader behavior and its low cost.
          if (isModelLightMaterial(m)) {
            next.onBeforeCompile = m.onBeforeCompile; next.customProgramCacheKey = m.customProgramCacheKey;
            next.defaultAttributeValues = m.defaultAttributeValues;
          }
          next.userData.styledFade = true; next.transparent = true; next.opacity = 0.18; next.depthWrite = false; scaleStyledFadeAlpha(m, next); return next;
        };
        object.material = Array.isArray(object.material) ? object.material.map(clone) : clone(object.material);
        fadeCopies.set(object, object.material);
      });
      const buildings = new Set(Object.values(twin.groups.levels).filter(g => g.visible).map(g => g.userData.buildingId));
      for (const domain of ['roof', 'gableFull', 'gableCut']) for (const group of twin.groups[domain].children) group.visible = buildings.has(group.userData.buildingId);
      sun.shadow.needsUpdate = true;
      invalidateSelectionBounds();
      applyLights(); paintSelection(); render();
    },
    setSheet(spec) {
      clearSheet(); sheetSpec = spec;
      if (!spec || !twin || disposed) return;
      const building = plan.buildings.find(b => b.id === spec.buildingId);
      const level = building?.levels.find(l => l.id === spec.levelId);
      const parent = twin.groups.levels[`${spec.buildingId}:${spec.levelId}`];
      if (!level || !parent || !(spec.reg?.scale > 0)) return;
      if (!spec.masterSize) console.warn('Drawing master size is unavailable; using the displayed image size for this sheet.');
      const version = sheetRevision;
      const elevation = buildingGround(plan, building) + (building.base || 0) + level.elevation;
      sheet = { ready: false, object: null, elevationFt: elevation,
        widthFt: (spec.masterSize?.[0] || 0) * spec.reg.scale, depthFt: (spec.masterSize?.[1] || 0) * spec.reg.scale };
      new THREE.TextureLoader().load(spec.url, texture => {
        if (disposed || version !== sheetRevision) { texture.dispose(); return; }
        const width = texture.image.naturalWidth || texture.image.width, height = texture.image.naturalHeight || texture.image.height;
        const master = spec.masterSize || [width, height], ratio = [master[0] / width, master[1] / height];
        const reg = spec.reg, angle = (reg.angle || 0) * Math.PI / 180, c = Math.cos(angle), s = Math.sin(angle);
        const at = (x, y) => {
          const u = (x * ratio[0] - reg.origin_px[0]) * reg.scale, v = (reg.origin_px[1] - y * ratio[1]) * reg.scale;
          return [c * u - s * v + reg.offset[0], 0.015, -(s * u + c * v + reg.offset[1])];
        };
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute([at(0, height), at(width, height), at(width, 0), at(0, 0)].flat(), 3));
        geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
        geometry.setIndex([0, 1, 2, 0, 2, 3]); geometry.computeVertexNormals();
        texture.colorSpace = THREE.SRGBColorSpace;
        const material = new THREE.MeshBasicMaterial({ fog: false, name: 'sheet', map: texture, transparent: true, opacity: spec.opacity ?? 0.6, depthWrite: false, side: THREE.DoubleSide });
        const object = markEditorOverlay(new THREE.Mesh(geometry, material));
        Object.assign(object.userData, { pieceId: `${building.id}:sheet:${level.id}`, kind: 'sheet', noOcclusion: true, buildingId: building.id });
        object.renderOrder = 1;
        sheet = { ready: true, object, elevationFt: elevation, widthFt: master[0] * reg.scale, depthFt: master[1] * reg.scale }; attachSheet(); render();
      }, undefined, () => { if (version === sheetRevision) { sheet = null; render(); } });
    },
    setView(id) {
      // P0 callers may still name a level without a building. Only resolve an
      // unambiguous match; all scene state and buttons use namespaced keys.
      if (twin && id !== 'ext' && !twin.groups.levels[id]) {
        const matches = Object.keys(twin.groups.levels).filter(key => key.endsWith(':' + id));
        if (matches.length === 1) id = matches[0];
      }
      if (!twin || (id !== 'ext' && !twin.groups.levels[id])) return;
      visibleLevels = null;
      pieceVisibility?.setLevels(null);
      pieceVisibility?.apply(scene);
      if (view.levels) {
        if (id === 'ext') view.levels.go({level: 'house'}, {immediate: true});
        else { const frame = floorFrame(id); view.levels.go({building: frame.building.id, floor: frame.level.id}, {immediate: true}); }
        return;
      }
      if (viewing) {
        if (id === 'ext') { viewing.select(id); view.setCamera('front'); }
        else {
          const frame = floorFrame(id), focus = floorFocus(frame);
          // Keep the orbit direction, centring and sizing it on this floor.
          const offset = camera.position.clone().sub(controls.target).normalize();
          controls.target.set(focus.x * FT, frame.elevation * FT, -focus.y * FT);
          camera.position.copy(controls.target).addScaledVector(offset, Math.max(20, focus.span * 1.4) * FT);
          viewing.select(id);
          controls.update();
        }
        render(); return;
      }
      restoreSelection(); restoreFloors();
      state.view = id;
      visibleLevels = null;
      const ext = id === 'ext', ids = Object.keys(twin.groups.levels).sort((a, b) => twin.levelElevations[a] - twin.levelElevations[b]);
      const buildingId = ext ? null : twin.groups.levels[id].userData.buildingId;
      const isFirst = id === ids.find(key => twin.groups.levels[key].userData.buildingId === buildingId);
      twin.groups.roof.visible = twin.groups.gableFull.visible = ext;
      twin.groups.gableCut.visible = !ext && !isFirst;
      for (const level of ids) twin.groups.levels[level].visible = ext || (twin.groups.levels[level].userData.buildingId === buildingId && twin.levelElevations[level] <= twin.levelElevations[id]);
      for (const domain of ['roof', 'gableFull', 'gableCut']) for (const group of twin.groups[domain].children) group.visible = ext || group.userData.buildingId === buildingId;
      sun.shadow.needsUpdate = true;
      invalidateSelectionBounds();
      applyLights(); paintSelection(); render();
    },
    setTime(time) {
      // Idle restores the saved state before asking to reapply its clock look.
      if (time === 'scrub' && Number.isFinite(state.previewHour)) return view.scrubTime(state.previewHour, {commit:true});
      if (!['now', 'day', 'night'].includes(time)) return;
      const moved = state.time !== time;
      state.time = time;
      if(time==='now' && state.weatherPreview)weatherPreview.set(null);
      if(time==='now' && state.seasonPreview)seasonPreview.set(null);
      state.previewHour = null;
      resetPreviewIdle(); updateTime(moved);
    },
    scrubTime(hour, {commit = false} = {}) {
      if (!Number.isFinite(hour)) return;
      state.time = 'scrub';
      state.previewHour = Math.round(Math.max(0, Math.min(24, hour)) * 12) / 12;
      resetPreviewIdle();
      if (commit) updateTime(true, true);
      else {
        applyTimeLook(false, true, true); render();
        el.dispatchEvent(new CustomEvent('twintimechange', {detail:state.time}));
      }
    },
    setMirrorStillHz(hz) { reflections.setMirrorStillHz(hz); render(); },
    setProbeCloudSeconds(seconds) { reflections.setProbeCloudSeconds(seconds); },
    async setStage(next, { rebuild = true } = {}) {
      if (next?.mirror_still_hz !== undefined) reflections.setMirrorStillHz(next.mirror_still_hz);
      if (next?.probe_cloud_s !== undefined) reflections.setProbeCloudSeconds(next.probe_cloud_s);
      if (!next || !Number.isFinite(next.radius) || next.radius < 30 || next.radius > 1000) return;
      const radius = next.radius_override === undefined ? next.radius : next.radius_override;
      if (radius !== null && (!Number.isFinite(radius) || radius < 30 || radius > 1000)) return;
      const before = JSON.stringify(stageForPlan(plan));
      stageOverride = radius;
      syncStage(plan);
      if (rebuild && before !== JSON.stringify(stageForPlan(plan))) await view.rebuild(plan);
    },
    setUnlit(on, { deferRender = false } = {}) {
      on = !!on;
      if (state.unlit === on) return;
      restoreMode();
      state.unlit = on;
      reflections.setUnlit(on);
      if (on) {
        shadowAutoUpdate = renderer3.shadowMap.autoUpdate;
        renderer3.shadowMap.autoUpdate = false;
        view.bake?.stop();
      } else {
        renderer3.shadowMap.autoUpdate = shadowAutoUpdate;
        sun.shadow.needsUpdate = true;
      }
      if (deferRender) {
        applyTimeLook(); applyLights(); view.onTimeLook?.();
      } else updateTime();
      if ((!on || editor) && twin) startBake();
    },
    // Editor viewport mode: lit | unlit | wireframe | litwire | clay. Unlit
    // keeps its own path; the other override passes branch on state.viewMode.
    setViewMode(mode) {
      if (!VIEW_MODES.includes(mode)) return false;
      const previous = state.viewMode;
      state.viewMode = mode;
      const wantUnlit = mode === 'unlit';
      if (state.unlit !== wantUnlit) {
        if (wantUnlit || mode === 'lit') {
          view.setUnlit(wantUnlit);
          return true;
        }
        view.setUnlit(false, { deferRender: true });
        if (mode === 'wireframe' || mode === 'clay') applyActiveMode(twin?.root);
        warmViewMode(mode);
        render();
        return true;
      }
      if (previous === mode) return true;
      modeMaterials.restore();
      if (mode === 'clay' || mode === 'lit' || mode === 'litwire') sun.shadow.needsUpdate = true;
      if (mode === 'wireframe' || mode === 'clay') applyActiveMode(twin?.root);
      warmViewMode(mode);
      render();
      return true;
    },
    viewMode() { return state.viewMode; },
    // Game view hides every editor overlay (EDITOR_LAYER) and skips the GIZMO_LAYER pass.
    setGameView(on) {
      state.gameView = !!on;
      for (const c of [perspective, orthographic]) {
        if (state.gameView) c.layers.disable(EDITOR_LAYER); else c.layers.enable(EDITOR_LAYER);
      }
      paintSelection({ renderNow: false }); render();
      return state.gameView;
    },
    gameView() { return state.gameView; },
    setSite(next) {
      if (JSON.stringify(site) === JSON.stringify(next || {})) return;
      site = next || {}; updateTime();
    },
    setKit(next) {
      // Material watchers retain this manifest's identity across style changes.
      const manifest = kit.manifest || {};
      for (const id of Object.keys(manifest)) delete manifest[id];
      Object.assign(manifest, next.manifest || {});
      for (const key of Object.keys(kit)) delete kit[key];
      Object.assign(kit, next, { manifest });
      lookPlan = null;
    },
    setLiveLamps(on) {
      // Drawn from the view's own state both ways, never restored from a copy:
      // a floor change, a late sky, a rebuild or Day/Night while in Lights mode
      // all show on leaving it.
      if (liveLamps === !!on) return;
      liveLamps = !!on;
      reflections.request();
      applyLights(); render();
    },
    setCamera(name) {
      if (!['front', 'back', 'orbit', 'porch', 'rear', 'top'].includes(name)) return;
      perspective.up.set(0, 1, 0); useCamera(perspective);
      state.camera = name;
      const { x, y, span } = bounds, k = span / 38;
      const positions = { front: [x - 41 * k, 22 * k, y - 69 * k], porch: [x + 59 * k, 22 * k, y - 45 * k], rear: [x + 27 * k, 34 * k, y + 57 * k], top: [x, 105 * k, y - 0.01] };
      const [cx, cy, cz] = positions[name === 'back' ? 'rear' : name === 'orbit' ? 'porch' : name];
      camera.position.set(cx * FT, cy * FT, -cz * FT);
      controls.target.set(x * FT, (name === 'top' ? 3 : 8) * FT, -y * FT);
      // A named camera is a framing change, not an outward zoom gesture.
      viewing?.rebasePin(); controls.update(); render();
    },
    frameSelection(fallback = null) {
      const { focus } = selectionFocus();
      if (focus.isEmpty() && fallback) {
        const row = lookupSelectionBox(fallback);
        if (row) focus.copy(row.box);
      }
      if (focus.isEmpty()) return false;
      const target = focus.getCenter(new THREE.Vector3()), offset = camera.position.clone().sub(controls.target);
      const axis = offset.lengthSq() > 1e-12 ? offset.normalize() : camera.getWorldDirection(new THREE.Vector3()).negate();
      controls.target.copy(target);
      if (camera.isPerspectiveCamera) {
        const canvas = renderer3.domElement, aspect = Math.max(1, canvas.clientWidth) / Math.max(1, canvas.clientHeight);
        const halfFov = Math.atan(Math.tan(camera.fov * Math.PI / 360) * Math.min(1, aspect));
        const distance = Math.max(6 * FT, focus.getBoundingSphere(new THREE.Sphere()).radius / Math.sin(halfFov) * 1.25);
        camera.position.copy(target).addScaledVector(axis, distance);
      } else {
        placeOrthoDepth(target, axis, focus);
        camera.lookAt(target); camera.updateMatrixWorld(true);
        fitOrthoFocus(focus);
        const aspect = Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight);
        camera.left = -camera.top * aspect; camera.right = -camera.left; camera.updateProjectionMatrix();
      }
      viewing?.rebasePin(); controls.update(); controls.dispatchEvent({ type: 'change' }); render();
      return true;
    },
    setOrtho(name) {
      const axes = { top: [0, 1, 0], front: [0, 0, 1], back: [0, 0, -1], left: [-1, 0, 0], right: [1, 0, 0] };
      if (!axes[name]) return;
      const continuing = !!view.orthoName();
      if (camera.isPerspectiveCamera) perspectivePose = poseOf();
      const all = currentSelectionBoxes({ fresh: true }).list;
      const sceneBox = orthoSceneBox(all);
      const { focus, members } = selectionFocus();
      if (focus.isEmpty()) {
        const key = view.selectionFloor(), frame = floorFrame(key);
        const selectedBuilding = members.find(p => p.kind === 'building');
        const building = frame?.building?.id || selectedBuilding?.id || selectedBuilding?.pieceId;
        for (const row of all) if (building && row.buildingId === building && (!frame || row.level === frame.level.id || row.levelKey === key)) focus.union(row.box);
        if (focus.isEmpty() && frame) {
          const f = floorFocus(frame);
          focus.setFromCenterAndSize(new THREE.Vector3(f.x * FT, (frame.elevation + frame.level.ceiling / 2) * FT, -f.y * FT), new THREE.Vector3(f.span * FT, frame.level.ceiling * FT, f.span * FT));
        }
      }
      if (focus.isEmpty()) focus.copy(sceneBox);
      const target = continuing ? controls.target.clone() : focus.getCenter(new THREE.Vector3());
      orthographic.up.set(...(name === 'top' ? [0, 0, -1] : [0, 1, 0]));
      useCamera(orthographic, true); state.camera = `ortho-${name}`; lastOrtho = name;
      controls.target.copy(target); placeOrthoDepth(target, new THREE.Vector3(...axes[name]), focus, sceneBox);
      camera.lookAt(target); camera.updateMatrixWorld(true);
      if (!continuing) fitOrthoFocus(focus);
      controls.update(); viewing?.rebasePin(); resize();
      controls.dispatchEvent({ type: 'change' });
    },
    setPerspective({ orbit = false } = {}) {
      if (camera.isPerspectiveCamera) return;
      if (orbit && camera.isOrthographicCamera) {
        const target = controls.target.clone(), direction = camera.position.clone().sub(target).normalize();
        const span = (camera.top - camera.bottom) / camera.zoom;
        if (view.orthoName() === 'top') direction.set(0, Math.cos(Math.PI / 180), Math.sin(Math.PI / 180));
        perspective.up.set(0, 1, 0); useCamera(perspective);
        controls.minPolarAngle = 0; controls.maxPolarAngle = Math.PI;
        camera.position.copy(target).addScaledVector(direction, span * camera.zoom / (2 * Math.tan(camera.fov * Math.PI / 360)));
        controls.target.copy(target); state.camera = 'orbit'; controls.update(); render();
      } else if (perspectivePose) { restorePose(perspectivePose); render(); }
      else view.setCamera('front');
      controls.dispatchEvent({ type: 'change' });
    },
    // Look from one lot point at another (feet; z above the ground). The editor
    // opens this way (M3); later rebuilds keep the camera as it was left.
    aim(position, target) {
      perspective.up.set(0, 1, 0); useCamera(perspective);
      cameraMoved = true;
      camera.position.set(position[0] * FT, position[2] * FT, -position[1] * FT);
      controls.target.set(target[0] * FT, target[2] * FT, -target[1] * FT); controls.update(); render();
    },
    async capture(names, width = 1280, height = 800) {
      if (disposed) throw new Error('This twin has been disposed.');
      width = Math.max(1, Math.floor(width)); height = Math.max(1, Math.floor(height));
      const previous = {
        ...poseOf(), perspectivePose, lastOrtho, perspectiveControls,
        aspect: camera.aspect, name: state.camera, target3: renderer3.getRenderTarget(),
        size: renderer3.getSize(new THREE.Vector2()), pixelRatio: renderer3.getPixelRatio(),
      };
      const out = [];
      try {
        // Read the canvas after the same output transform as the screen.
        // Render and read synchronously, before the drawing buffer is cleared.
        renderer3.setRenderTarget(null);
        renderer3.setPixelRatio(1); renderer3.setSize(width, height, false);
        post?.setSize(width, height, 1);
        for (const name of names) {
          view.setCamera(name);
          camera.aspect = width / height; camera.updateProjectionMatrix();
          render(); out.push(renderer3.domElement.toDataURL('image/png'));
        }
        return out;
      } finally {
        renderer3.setPixelRatio(previous.pixelRatio); renderer3.setSize(previous.size.x, previous.size.y, false);
        post?.setSize(previous.size.x, previous.size.y, previous.pixelRatio);
        renderer3.setRenderTarget(previous.target3);
        restorePose(previous); perspectivePose = previous.perspectivePose; lastOrtho = previous.lastOrtho; perspectiveControls = previous.perspectiveControls;
        camera.aspect = previous.aspect; camera.updateProjectionMatrix(); render();
      }
    },
    stats() { return { ...lastStats, ...(environmentLight && {environmentLight:{
      correction:{top:[...skyCorrection.top], bottom:[...skyCorrection.bottom]}, measurements:environmentMeasurements,
    }}), ...(bakedViewer && {
      baked: bakedViewer.stats(), heldLowTextureBytes: view.bake?.heldTextureBytes?.() ?? 0,
    }) }; },
    afterNextRender() { return new Promise(resolve => editFrames.add(resolve)); },
    async runProbe(seconds = 20) {
      if (disposed || !view.ready) throw new Error('The twin is not ready.');
      if (probeRun) throw new Error('A performance probe is already running.');
      if (!Number.isFinite(seconds) || seconds <= 0) throw new Error('Probe seconds must be a positive finite number.');
      const previous = {
        ...poseOf(), perspectivePose, lastOrtho, perspectiveControls,
        view: state.view, enabled: controls.enabled,
      };
      try {
        controls.enabled = false;
        view.setView('ext'); view.setCamera('front');
        const offset = camera.position.clone().sub(controls.target);
        return await new Promise((resolve, reject) => {
          probeRun = {
            resolve, reject, start: performance.now(), previous: performance.now(),
            exterior: seconds * 1000, floor: Math.max(1, Math.min(5, seconds / 4)) * 1000,
            floorIds: Object.keys(twin.groups.levels)
              .sort((a, b) => twin.levelElevations[a] - twin.levelElevations[b]).slice(0, 2),
            angle: Math.atan2(offset.z, offset.x), radius: Math.hypot(offset.x, offset.z), height: offset.y,
            stage: 'ext', frames: 0, samples: [], drawCalls: 0, triangles: 0,
          };
        });
      } finally {
        controls.enabled = previous.enabled;
        if (!disposed) {
          view.setView(previous.view);
          restorePose(previous); perspectivePose = previous.perspectivePose; lastOrtho = previous.lastOrtho; perspectiveControls = previous.perspectiveControls; render();
        }
      }
    },
    // Previews may install a plan with deferred cover or an item change that
    // needs generation. An unchanged release plan must still finish that work.
    // Fallback scopes stay pending for the answer; a local release must not
    // generate them before authoritative topology arrives.
    hasPendingPreview({release = false} = {}) {
      const payable = [...pendingStructureScopes].some(([id, scope]) => {
        if (!release || !scope.preview) return !release || !scope.fallback;
        const before = pendingStructurePlans.get(id), after = plan.buildings.find(b => b.id === id);
        if (!before || !after) return false;
        const resolved = resolveStructureScope(before, after, scope);
        // Eligibility is a read. Feeding this expanded read closure back as
        // topology debt makes settle expand it a second time (and mistakes
        // unchanged upstairs roof readers for stairwell topology edits).
        return !resolved.fallback;
      });
      return pendingPostCover.size > 0 || pendingItemPlans.size > 0
        || !!pendingHouseExposure || !!pendingYardExposure && !view.yardSettling || payable
        || plan !== heldSeats && plan.buildings.some(b => unseatedLamps(lampsOf(b.id), b));
    },
    fireplaceShedCheck(building,id) { return twin?.buildings.get(building)?.model.fireplaceShedChecks?.get(`${building}:${id}`) || null; },
    // Fireplace width changes its recess, mantel ends and (Flush) the wall cut.
    // Generate through the ordinary scoped settle path rather than stretching
    // those details. Coalesce pointer frames while a patch is in flight.
    beginRunDrag(buildingId,runId){
      if(runDrag){if(runDrag.building===(buildingId.id||buildingId)&&runDrag.id===runId)return runDrag.live.group;runDrag.live.dispose();runDrag=null;pieceVisibility.apply(scene);}
      const b=plan.buildings.find(b=>b.id===(buildingId.id||buildingId)),r=b?.runs?.find(r=>r.id===runId);
      if(!r)return null;
      const level=floorPiece(r)?b.rooms.find(rm=>rm.id===r.host.floor)?.level:b.walls.find(w=>w.id===r.host.wall)?.level;
      const parent=twin?.groups.levels[`${b.id}:${level}`],parts=(twin?.pickObjects.get(`${b.id}:${r.id}`)?.userData.partObjects||[]).map(p=>p.object);
      const partsFor=id=>(twin?.pickObjects.get(`${b.id}:${id}`)?.userData.partObjects||[]).map(p=>p.object);
      const live=createRunDrag({building:b,run:r,parent,parts,partsFor,boxGeometry,tier});if(!live)return null;
      runDrag={live,building:b.id,id:r.id,source:plan,next:plan};render();return live.group;
    },
    liveRunFit(building,run){
      return runDrag?.building===building.id&&runDrag.id===run.id?runDrag.live.fit(building,run):null;
    },
    async dragRun(flat){
      const g=runDrag;if(!g)return view.previewRoomFireplace(flat);
      g.next=flat;const b=flat.buildings.find(b=>b.id===g.building),r=b?.runs?.find(r=>r.id===g.id);
      if(b&&g.live.update(b,r)){render();return Promise.resolve();}
      if(b)g.live.preview(b);render();return Promise.resolve();
    },
    async endRunDrag({commit=false,plan:flat=null,restore=null,save=null}={}){
      const g=runDrag;if(!g){
        if(commit){await view.previewRoomFireplace();if(save)await save();}
        else if(restore)await view.previewRoomFireplace(restore);
        return;
      }
      try{
        if(commit){scene.attach(g.live.group);await view.settle(flat||g.next);g.live.group.visible=false;}
      }finally{g.live.dispose();runDrag=null;pieceVisibility.apply(scene);render();}
      // Install release geometry before the save callback inspects the scene.
      // Its usual equal-plan settle is then a no-op, with no regeneration.
      if(commit&&save)await save();
    },
    previewRun(flat = null) { return runDrag&&flat?view.dragRun(flat):view.previewRoomFireplace(flat); },
    previewRoomFireplace(flat = null) {
      if(flat)roomFireplacePreviewPlan=flat;
      if(roomFireplacePreviewWork)return roomFireplacePreviewWork;
      if(!roomFireplacePreviewPlan)return Promise.resolve();
      roomFireplacePreviewWork=(async()=>{
        while(roomFireplacePreviewPlan&&!disposed){
          const next=roomFireplacePreviewPlan;roomFireplacePreviewPlan=null;
          await view.settle(next);
        }
      })().finally(()=>{roomFireplacePreviewWork=null;});
      return roomFireplacePreviewWork;
    },
    rebuildLevel(buildingId, levelId, flat, touched = null, { keep = false, postPreview = false } = {}) {
      const key = `${buildingId}:${levelId}`, group = twin?.groups.levels[key];
      const before = plan.buildings.find(b => b.id === buildingId), after = flat.buildings.find(b => b.id === buildingId);
      if (!group || !before || !after) return;
      wakeHeldModels();
      // Every preview, including a non-opening deform, invalidates an older
      // asynchronous ghost fallback for this building.
      const stamp = (openingVersions.get(buildingId) || 0) + 1;
      openingVersions.set(buildingId, stamp);
      pieceVisibility?.restore({ keepHiddenPads: true });
      // A drag preview is reversible. Its detached bake keeps the authored plan
      // and waits on the gesture; committing it calls syncBake below.
      if (!editor || keep) view.bake?.stop();
      // Live previews update owned ranges in material batches independently of focus.
      // Keep selection materials alive throughout a gesture. Replacing every
      // tinted/ghosted material per update churns the renderer's shader cache.
      const changedPieces = new Set();
      let patchedOpeningObjects = null;
      const structureBaseline = pendingStructurePlans.get(buildingId) || before;
      const structural = unionStructureScopes(structurePreview(before, after), pendingStructureScopes.get(buildingId));
      if (structural) {
        pendingStructurePlans.set(buildingId, structureBaseline);
        pendingStructureScopes.set(buildingId, structural);
      }
      const wallsBefore = new Map(before.walls.map(w => [w.id, w]));
      const roomsBefore = new Map(before.rooms.map(r => [r.id, r]));
      // A structural preview stretches its own openings with their walls.
      // Unrelated opening walls and gable fills must still be recut live.
      const gableChanges = changedGableOpenings(before, after);
      const openingWalls = new Set([...changedOpeningWalls(before, after, levelId), ...gableChanges.walls].filter(id => !structural?.walls.has(id)));
      const gableSections = new Set([...gableChanges.sections, ...(pendingGableSections.get(buildingId) || [])].filter(id => !structural?.roofs?.has(id)));
      const affected = (list, pieces) => touched && !((openingWalls.size || gableSections.size) && ['anchors', 'items'].includes(list))
        ? pieces.filter(p => touched[list]?.includes(p.id)) : pieces;
      const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
      // Only ordinary item placement, uniform scale and yaw deform here.
      // Preserve generation for lamp mounts, axis scales, finishes and future
      // shape fields even when a preview already installed the release plan.
      const itemShape = b => (b.items || []).map(p => Object.fromEntries(Object.entries(renderRecord(p))
        .filter(([k]) => !['host', 'position', 'offset', ...(p.object_kind !== 'lamp' ? ['scale', 'rotation'] : [])].includes(k))));
      const gableShape = b => gableOpenings(b).map(o => Object.fromEntries(Object.entries(o)
        .filter(([k]) => !['section', 'gable', 'x', 'y', 'at', 'width', 'sill', 'head'].includes(k))));
      const itemBaseline = pendingItemPlans.get(buildingId) || before;
      if (!same(itemShape(itemBaseline), itemShape(after))
          || !same(gableShape(itemBaseline), gableShape(after))) pendingItemPlans.set(buildingId, itemBaseline);
      else pendingItemPlans.delete(buildingId);
      // A later imported preview may arrive before the previous wall job is
      // ready. Its final patch must include every still-pending wall, including
      // the old wall of an opening that was rehosted during the gesture.
      for (const id of pendingOpeningWalls.get(buildingId) || []) openingWalls.add(id);
      const regenerated = new Set([...openingWalls, ...gableSections]);
      for (const o of [...(before.openings || []), ...(after.openings || [])])
        if (openingWalls.has(o.wall) || gableSections.has(o.section)) regenerated.add(o.id);
      const openingChildren = new Set((after.anchors || []).filter(p => openingWalls.has(p.host?.wall)).map(p => p.id));
      for (const id of openingChildren) regenerated.add(id);
      // Kitchens share material batches across their level. Replace every run
      // in that batch when an opening changes, including a former/removed run.
      const kitchenLevels=new Set((after.walls||[]).filter(w=>openingWalls.has(w.id)).map(w=>w.level));
      for(const b of [before,after])for(const r of b.runs||[]){
        const levelId=b.walls?.find(w=>w.id===r.host?.wall)?.level??b.rooms?.find(rm=>rm.id===r.host?.floor)?.level;
        if(kitchenLevels.has(levelId))regenerated.add(r.id);
      }
      if (openingWalls.size || gableSections.size) {
        // Live frames use the plain patch. Ghost batching (including its dashed
        // lines and animation closure) is restored once input stops.
        if (openingPatchHasGhost(before, after, openingWalls, gableSections, gableChanges.openings)) {
          ghostOpeningPreviews.add(buildingId);
          if (!keep) {
            pendingOpeningWalls.delete(buildingId);
            pendingGableSections.delete(buildingId);
            plan = flat; view.plan = flat;
            // Callers do not await rebuildLevel; report a failed rebuild here.
            return view.finishOpeningPreview(buildingId).catch(error => console.error('Ghost outline rebuild failed', error));
          }
        }
        restoreSelection(); focusStyle.restore(); restoreMode();
        const entry = twin.buildings.get(buildingId), model = entry.model, owner = twin;
        const patch = buildOpeningPatch(flat, after, openingWalls, kit, tier, {
          showAnchors: !!view.showAnchors, editableLevel: twin.editableLevel, viewing: !editor, reuseMaterials: model.materials,
          openingChildren, gableSections, openingRoofContext: model.openingRoofContexts?.get(buildingId) || null,
        });
        if (patch.openingRoofContexts?.has(buildingId)) {
          (model.openingRoofContexts ||= new Map()).set(buildingId, patch.openingRoofContexts.get(buildingId));
        }
        pendingOpeningWalls.set(buildingId, openingWalls);
        if (gableSections.size) pendingGableSections.set(buildingId, gableSections);
        const keys = new Set([...regenerated].map(id => `${buildingId}:${id}`));
        const gableOnly = gableSections.size ? new Set([...gableSections].map(id => `${buildingId}:${id}`)) : null;
        const imported = (after.openings || []).some(o => (openingWalls.has(o.wall) || gableSections.has(o.section)) && o.model)
          || (after.runs||[]).some(r=>regenerated.has(r.id)&&r.elements?.some(e=>e.model||e.fixtures?.some(v=>v.model)));
        const install = () => {
          if (!disposed && twin === owner && openingVersions.get(buildingId) === stamp) {
            if (imported) { pieceVisibility?.restore({ keepHiddenPads: true }); restoreSelection(); focusStyle.restore(); restoreMode(); }
            const patched = installOpeningPatch(model, patch, keys, { domains: entry.domains, gableOnly });
            pendingOpeningWalls.delete(buildingId);
            pendingGableSections.delete(buildingId);
            for (const [name, material] of patch.materials) { model.materials.set(name, material); twin.materials.set(name, material); }
            for (const object of patched) {
              captureBakeMaterials(object);
              // Async imports install after the cover block below has run.
              if (imported) writeWeatherOpen(object, twin.skyCover);
            }
            if (imported) {
              pieceVisibility?.apply(scene); paintSelection({ renderNow: false }); invalidateSelectionBounds();
              sun.shadow.needsUpdate = true; reflections.request(); render();
            } else patchedOpeningObjects = patched;
          }
          disposeObject(patch.root, {keepMaterials: new Set([...model.materials.values(), ...owner.materials.values()])});
        };
        // Procedural openings update synchronously during a handle drag. Imported
        // models finish off-scene, and stale jobs never overwrite a newer drag.
        if (imported) {
          const work = patch.ready.then(install).finally(() => openingJobs.delete(work));
          openingJobs.add(work);
        } else install();
        // Even a kept, cold-exact patch leaves the building's generation key
        // and registered bake-source snapshot at the pre-patch plan. buildTwin
        // must not reuse that mutated model for the old key (e.g. Undo).
        model.stale = true;
        for (const key of keys) changedPieces.add(key);
      }
      const direction = wall => {
        const x = wall.to[0] - wall.from[0], y = wall.to[1] - wall.from[1], length = Math.hypot(x, y);
        return { x: x / length, y: y / length, length };
      };
      const update = (id, deform, room = null, normalTransform = null, pick = {}) => {
        const piece = ownerKey(buildingId, id, pick, before), record = twin.pieceBounds.get(piece);
        if (!record) return;
        changedPieces.add(piece);
        const objects = twin.pieces.get(piece) || [], changed = new Set();
        const proxy = twin.pickObjects.get(piece);
        const box = new THREE.Box3();
        let moved = false;
        for (const object of [...objects, proxy].filter(Boolean)) {
          if (changed.has(object.geometry)) continue;
          changed.add(object.geometry);
          let geometry = object.geometry;
          if (!geometry?.attributes.position) continue;
          const ranges = object.userData.snapRanges;
          const owned = ranges?.filter(r => ownerKey(r.buildingId, r.pieceId, r, before) === piece);
          if (ranges && !owned.length) continue;
          // A batch without ownership metadata cannot safely move as a whole.
          // The pick proxy and explicitly tagged single-piece meshes are safe.
          if (!ranges && (object.userData.merged || twin.editableLevel !== key && object !== proxy
              && (ownerKey(object.userData.buildingId, object.userData.pieceId, object.userData, before) !== piece))) continue;
          // Bounds for batches stay conservative during a gesture. Scan the
          // complete buffer only once, then expand them from the changed ranges.
          if (owned && !geometry.boundingBox) geometry.computeBoundingBox();
          if (room && object !== proxy && object.isMesh) {
            const level = after.levels.find(l => l.id === levelId);
            const holes = stairHoles(after, level);
            if (ranges) {
              // Unfocused levels batch several pieces into one buffer. Replace
              // only this room's ranges, preserving the other pieces and calls.
              const chunks = ranges.map(r => {
                if (!owned.includes(r)) return null;
                let min = Infinity, max = -Infinity;
                for (let i = r.start; i < r.start + r.count; i++) {
                  const y = geometry.attributes.position.getY(i); min = Math.min(min, y); max = Math.max(max, y);
                }
                // Rotating a flat floor into X/Z leaves sub-micron Y noise;
                // keep it flat instead of adding extrusion faces each frame.
                const poly = stairFloorGeometry(room.polygon, min, max - min < 1e-6 ? min : max, holes);
                if (!poly.index) return poly;
                const triangles = poly.toNonIndexed(); poly.dispose(); return triangles;
              });
              const sameCounts = chunks.every((g, i) => !g || g.attributes.position.count === ranges[i].count);
              if (sameCounts) {
                // Most drag frames keep the triangulation size: reuse every
                // attribute array and upload only this room's changed ranges.
                for (const [name, attribute] of Object.entries(geometry.attributes)) {
                  chunks.forEach((chunk, index) => {
                    if (!chunk) return;
                    const r = ranges[index], source = chunk.attributes[name];
                    for (let i = 0; i < r.count; i++) for (let c = 0; c < attribute.itemSize; c++)
                      attribute.setComponent(r.start + i, c, source ? source.getComponent(i, c) : 0);
                    attribute.addUpdateRange(r.start * attribute.itemSize, r.count * attribute.itemSize);
                  });
                  attribute.needsUpdate = true;
                }
              } else {
                const replacement = new THREE.BufferGeometry();
                for (const [name, attribute] of Object.entries(geometry.attributes)) {
                  const values = [];
                  ranges.forEach((r, index) => {
                    const chunk = chunks[index], attr = chunk?.attributes[name] || attribute;
                    const start = chunk ? 0 : r.start, count = chunk ? chunk.attributes.position.count : r.count;
                    for (let i = start; i < start + count; i++) for (let c = 0; c < attribute.itemSize; c++)
                      values.push(chunk && !chunk.attributes[name] ? 0 : attr.getComponent(i, c));
                  });
                  replacement.setAttribute(name, new THREE.Float32BufferAttribute(values, attribute.itemSize));
                }
                let start = 0;
                ranges.forEach((r, i) => { r.start = start; r.count = chunks[i]?.attributes.position.count ?? r.count; start += r.count; });
                replacement.userData = { ...geometry.userData, snapRanges: ranges };
                replacement.boundingBox = geometry.boundingBox.clone();
                object.geometry = replacement;
              }
              chunks.forEach(g => g?.dispose());
            } else {
              geometry.computeBoundingBox();
              object.geometry = stairFloorGeometry(room.polygon, geometry.boundingBox.min.y, geometry.boundingBox.max.y, holes);
            }
            if (geometry !== object.geometry) geometry.dispose();
            geometry = object.geometry;
          } else {
            const positions = geometry.attributes.position;
            for (const range of owned || [{ start: 0, count: positions.count }]) {
              for (let i = range.start; i < range.start + range.count; i++) {
                const p = deform(positions.getX(i), -positions.getZ(i), positions.getY(i));
                positions.setXYZ(i, p[0], p[2], -p[1]);
              }
              if (owned) positions.addUpdateRange(range.start * 3, range.count * 3);
            }
            positions.needsUpdate = true;
            if (normalTransform && geometry.attributes.normal) {
              // Imported models retain authored smooth normals. An object
              // transform rotates them rather than flattening each triangle.
              const normal = geometry.attributes.normal, n = new THREE.Vector3();
              for (const r of owned || [{start: 0, count: normal.count}]) {
                for (let i = r.start; i < r.start + r.count; i++) {
                  n.fromBufferAttribute(normal, i).applyMatrix3(normalTransform).normalize();
                  normal.setXYZ(i, n.x, n.y, n.z);
                }
                normal.addUpdateRange(r.start * 3, r.count * 3);
              }
              normal.needsUpdate = true;
            } else if (owned) {
              // snapRanges describe non-indexed triangles. Recompute only
              // their normals, preserving every neighbour's attributes.
              const normal = geometry.attributes.normal;
              const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3();
              for (const r of owned) {
                for (let i = r.start; i < r.start + r.count; i += 3) {
                  a.fromBufferAttribute(positions, i); b.fromBufferAttribute(positions, i + 1); c.fromBufferAttribute(positions, i + 2);
                  THREE.Triangle.getNormal(a, b, c, n);
                  for (let j = i; j < i + 3; j++) normal.setXYZ(j, n.x, n.y, n.z);
                }
                normal.addUpdateRange(r.start * 3, r.count * 3);
              }
              normal.needsUpdate = true;
            } else geometry.computeVertexNormals();
            moved ||= object !== proxy;
          }
          if (owned && owned.length !== ranges.length) {
            const point = new THREE.Vector3();
            for (const r of owned) for (let i = r.start; i < r.start + r.count; i++)
              geometry.boundingBox.expandByPoint(point.fromBufferAttribute(geometry.attributes.position, i));
            geometry.boundingBox.getBoundingSphere(geometry.boundingSphere ||= new THREE.Sphere());
          } else { geometry.computeBoundingBox(); geometry.computeBoundingSphere(); }
          if (object !== proxy) {
            if (owned) for (const r of owned) for (let i = r.start; i < r.start + r.count; i++)
              box.expandByPoint(new THREE.Vector3().fromBufferAttribute(geometry.attributes.position, i));
            else box.union(geometry.boundingBox);
          }
        }
        const lamp = moved && lampsOf(buildingId)?.get(piece);
        if (lamp?.lightAt) {
          const [x, y, z] = lamp.lightAt, p = deform(x, -z, y);
          lampsOf(buildingId).set(piece, {...lamp, lightAt: [p[0], p[2], -p[1]]});
        }
        if (!box.isEmpty()) {
          record.box.copy(box);
          if (room && proxy) {
            const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
            proxy.geometry.dispose(); proxy.geometry = new THREE.BoxGeometry(Math.max(.01, size.x), Math.max(.01, size.y), Math.max(.01, size.z)).translate(...centre.toArray());
          }
        }
      };
      for (const wall of affected('walls', after.walls).filter(w => w.level === levelId)) {
        if (regenerated.has(wall.id)) continue;
        const old = wallsBefore.get(wall.id);
        if (!old || same([old.from, old.to], [wall.from, wall.to])) continue;
        const a = direction(old), b = direction(wall);
        // Preserve the distances and widths of hosted holes while stretching
        // the solid run beyond them as an attached end moves.
        const fixed = Math.max(0, ...(before.openings || []).filter(o => o.wall === wall.id).map(o => o.at + o.width / 2));
        update(wall.id, (x, y, z) => {
          const dx = x - old.from[0], dy = y - old.from[1];
          const u = dx * a.x + dy * a.y, v = -dx * a.y + dy * a.x;
          const along = u <= fixed ? u : fixed + (u - fixed) * (b.length - fixed) / Math.max(.0001, a.length - fixed);
          return [wall.from[0] + along * b.x - v * b.y, wall.from[1] + along * b.y + v * b.x, z];
        });
      }
      for (const room of affected('rooms', after.rooms).filter(r => r.level === levelId)) {
        const old = roomsBefore.get(room.id);
        if (!old || same(old.polygon, room.polygon)) continue;
        update(room.id, (x, y, z) => [x, y, z], room);
      }
      let postTopology=false;
      const restorePostStyle=()=>{if(!postTopology){restoreSelection();postTopology=true;}};
      const oldPorches=new Map(allPorches(before).map(p=>[p.id,p]));
      for (const porch of allPorches(after)) {
        const old=oldPorches.get(porch.id), owner=after.rooms.find(r=>r.id===porch.id);
        if(!old || (owner?.level || porch.level || after.levels[0].id)!==levelId || same(old.columns,porch.columns))continue;
        const generate=twin.buildings.get(buildingId)?.model.postGeometry.get(porch.id);
        if(!generate)continue;
        // Explicit UV transforms share the porch's UV centre. Regenerate that
        // small set together, copying only its owned ranges into retained batches.
        for(const [id,fresh] of generate.columns(porch)) {
          const key=ownerKey(buildingId,id,{kind:'porch_post',parentPieceId:porch.id},after), model=twin.buildings.get(buildingId).model;
          let record=twin.pieceBounds.get(key),proxy=twin.pickObjects.get(key);
          if(!proxy && fresh){
            restorePostStyle();
            const data={kind:'porch_post',pieceId:id,parentPieceId:porch.id,buildingId,part:'column',bakePart:'column'};
            const finish=generate.material();let batch=null;
            generate.group.traverse(o=>{if(!batch && o.isMesh && !o.layers.isEnabled(PICK_LAYER) && o.material===finish && o.userData.snapRanges)batch=o;});
            if(!batch){const geometry=new THREE.BufferGeometry();for(const [name,size] of [['position',3],['normal',3],['uv',2]])geometry.setAttribute(name,new THREE.BufferAttribute(new Float32Array(0),size));
              batch=new THREE.Mesh(geometry,finish);Object.assign(batch.userData,data,{merged:true,snapRanges:[]});generate.group.add(batch);}
            batch.userData.snapRanges.push({...data,start:batch.geometry.attributes.position.count,count:0});
            model.pieces.set(key,[batch]);record={data,group:generate.group,box:new THREE.Box3()};model.pieceBounds.set(key,record);
            proxy=new THREE.Mesh(new THREE.BufferGeometry(),model.materials.get('pick'));Object.assign(proxy.userData,data);proxy.layers.set(PICK_LAYER);generate.group.add(proxy);model.pickObjects.set(key,proxy);twin.pieces.touch();
          }
          if(!record || !proxy){fresh?.dispose();continue;}
          const expanded=fresh?.index?fresh.toNonIndexed():fresh;
          const visited=new Set();
          for(const object of twin.pieces.get(key) || []) {
            const geometry=object.geometry;if(!geometry || visited.has(geometry))continue;visited.add(geometry);
            const owned=(object.userData.snapRanges || geometry.userData.snapRanges || []).filter(r=>r.pieceId===id && r.buildingId===buildingId && r.parentPieceId===porch.id);
            if(!owned.length)continue;
            for(const range of owned){
              const count=expanded?.attributes.position.count || 0;
              if(range.count!==count){
                restorePostStyle();
                const start=range.start,oldCount=range.count,shift=count-oldCount,groups=geometry.groups.map(g=>({...g}));
                for(const [name,target] of Object.entries(geometry.attributes)){
                  const size=target.itemSize,source=expanded?.attributes[name],next=new target.array.constructor(target.array.length+shift*size);
                  next.set(target.array.subarray(0,start*size));
                  if(source)next.set(source.array,start*size);
                  next.set(target.array.subarray((start+oldCount)*size),(start+count)*size);
                  geometry.setAttribute(name,new THREE.BufferAttribute(next,size,target.normalized).setUsage(target.usage));
                }
                const ranges=object.userData.snapRanges || geometry.userData.snapRanges;
                let passed=false;for(const row of ranges){if(row===range){row.count=count;passed=true;}else if(passed)row.start+=shift;}
                geometry.clearGroups();
                for(const g of groups){
                  const end=g.start+g.count;
                  if(g.start<start)geometry.addGroup(g.start,Math.min(end,start)-g.start,g.materialIndex);
                  if(end>start+oldCount)geometry.addGroup(Math.max(g.start,start+oldCount)+shift,end-Math.max(g.start,start+oldCount),g.materialIndex);
                }
                if(count && groups.length)geometry.addGroup(start,count,(groups.find(g=>g.start<=start && g.start+g.count>start) || groups.at(-1)).materialIndex);
                geometry.groups.sort((a,b)=>a.start-b.start);
                geometry.computeBoundingBox();
              }else for(const name of ['position','normal','uv']) {
                const source=expanded?.attributes[name],target=geometry.attributes[name];if(!source || !target)continue;
                target.array.set(source.array,range.start*target.itemSize);target.addUpdateRange(range.start*target.itemSize,range.count*target.itemSize);target.needsUpdate=true;
              }
            }
            if(!geometry.boundingBox)geometry.computeBoundingBox();
            if(fresh){fresh.computeBoundingBox();geometry.boundingBox.union(fresh.boundingBox);}
            geometry.boundingBox.getBoundingSphere(geometry.boundingSphere ||= new THREE.Sphere());
          }
          if(fresh){
            fresh.computeBoundingBox();record.box.copy(fresh.boundingBox);
            const size=record.box.getSize(new THREE.Vector3()),centre=record.box.getCenter(new THREE.Vector3());
            const pick=boxGeometry(Math.max(.01,size.x),Math.max(.01,size.y),Math.max(.01,size.z)).translate(...centre.toArray());
            if(proxy.geometry.attributes.position?.count===pick.attributes.position.count)for(const name of ['position','normal','uv'])proxy.geometry.attributes[name].copyArray(pick.attributes[name].array).needsUpdate=true;
            else proxy.geometry.copy(pick);
            proxy.geometry.computeBoundingBox();proxy.geometry.computeBoundingSphere();pick.dispose();proxy.visible=true;
          }else{record.box.makeEmpty();proxy.geometry.copy(new THREE.BufferGeometry());proxy.visible=false;}
          for(const {object} of proxy.userData.partObjects || [])object.geometry.copy(fresh || new THREE.BufferGeometry());
          changedPieces.add(key);if(expanded!==fresh)expanded.dispose();fresh?.dispose();
        }
        generate.refreshCover(porch);
      }
      const oldDoors = new Map(porchDoors(before).map(s => [`${s.porchId}:${s.id}`,s]));
      for (const stair of porchDoors(after)) {
        if (touched && !touched.porch_doors?.includes(stair.id) && !touched.rooms?.includes(stair.porchId)) continue;
        const old = oldDoors.get(`${stair.porchId}:${stair.id}`);
        if (!old || same(old.piece,stair.piece)) continue;
        const oldRoom = before.rooms?.find(r => r.id === old.porchId) || old.porch;
        const room = after.rooms?.find(r => r.id === stair.porchId) || stair.porch;
        const a = stairSide(before,oldRoom,old.piece), b = stairSide(after,room,stair.piece);
        if (!a || !b) continue;
        const scale = (stair.piece.width_ft ?? 3)/(old.piece.width_ft ?? 3);
        update(stair.id,(x,y,z) => {
          const dx=x-old.piece.at[0],dy=y-old.piece.at[1];
          const along=(dx*a.axis[0]+dy*a.axis[1])*scale, out=dx*a.out[0]+dy*a.out[1];
          return [stair.piece.at[0]+along*b.axis[0]+out*b.out[0], stair.piece.at[1]+along*b.axis[1]+out*b.out[1],z];
        },null,null,{kind:'porch_door',parentPieceId:stair.porchId});
      }
      const oldFireplaces = new Map(porchFireplaces(before).map(s => [`${s.porchId}:${s.id}`,s]));
      for (const stair of porchFireplaces(after)) {
        if (touched && !touched.porch_fireplaces?.includes(stair.id) && !touched.rooms?.includes(stair.porchId)) continue;
        const old = oldFireplaces.get(`${stair.porchId}:${stair.id}`);
        if (!old || same(old.piece,stair.piece)) continue;
        const oldRoom = before.rooms?.find(r => r.id === old.porchId) || old.porch;
        const room = after.rooms?.find(r => r.id === stair.porchId) || stair.porch;
        const a = stairSide(before,oldRoom,old.piece), b = stairSide(after,room,stair.piece);
        if (!a || !b) continue;
        const scale = (stair.piece.width_ft ?? 6)/(old.piece.width_ft ?? 6);
        update(stair.id,(x,y,z) => {
          const dx=x-old.piece.at[0],dy=y-old.piece.at[1];
          const along=(dx*a.axis[0]+dy*a.axis[1])*scale, out=dx*a.out[0]+dy*a.out[1];
          return [stair.piece.at[0]+along*b.axis[0]+out*b.out[0], stair.piece.at[1]+along*b.axis[1]+out*b.out[1],z];
        },null,null,{kind:'porch_fireplace',parentPieceId:stair.porchId});
      }
      const oldStairs = new Map(porchStairs(before).map(s => [`${s.porchId}:${s.id}`,s]));
      for (const stair of porchStairs(after)) {
        if (touched && !touched.porch_stairs?.includes(stair.id) && !touched.rooms?.includes(stair.porchId)) continue;
        const old = oldStairs.get(`${stair.porchId}:${stair.id}`);
        if (!old || same(old.piece,stair.piece)) continue;
        const oldRoom = before.rooms?.find(r => r.id === old.porchId) || old.porch;
        const room = after.rooms?.find(r => r.id === stair.porchId) || stair.porch;
        const a = stairSide(before,oldRoom,old.piece), b = stairSide(after,room,stair.piece);
        if (!a || !b) continue;
        const scale = (stair.piece.width_ft ?? 4)/(old.piece.width_ft ?? 4);
        update(stair.id,(x,y,z) => {
          const dx=x-old.piece.at[0],dy=y-old.piece.at[1];
          const along=(dx*a.axis[0]+dy*a.axis[1])*scale, out=dx*a.out[0]+dy*a.out[1];
          return [stair.piece.at[0]+along*b.axis[0]+out*b.out[0], stair.piece.at[1]+along*b.axis[1]+out*b.out[1],z];
        },null,null,{kind:'porch_stair',parentPieceId:stair.porchId});
      }
      for (const list of ['openings', 'anchors', 'items']) {
        const piecesBefore = new Map((before[list] || []).map(p => [p.id, p]));
        for (const piece of affected(list, after[list] || [])) {
          if (regenerated.has(piece.id)) continue;
          const old = piecesBefore.get(piece.id);
          if (!old) continue;
          const point = (building, p) => {
            if (p.host) return hostPoint(building, p.host, p.offset || 0);
            const wall = building.walls.find(w => w.id === p.wall);
            return wall ? hostPoint(building, { wall: wall.id, at: p.at, sill: p.sill }) : null;
          };
          try {
            const a = point(before, old), b = point(after, piece);
            const record = twin.pieceBounds.get(`${buildingId}:${piece.id}`);
            let parent = record?.group;
            while (parent && !parent.userData.levelKey) parent = parent.parent;
            if (list === 'items' && a && b && parent?.userData.levelKey === key) {
              const frame = cachedModelRecord(piece.asset, kit);
              const ma = hostedLampTransform(before, old, a, frame), mb = hostedLampTransform(after, piece, b, frame);
              if (ma || mb) {
                // A mounted copy's root is displaced by its back anchor and
                // spins about the surface normal. Carry the complete root
                // transform, including transitions to legacy wall placement.
                const matrix = (p, point, mount) => new THREE.Matrix4().compose(
                  mount ? mount.position.clone().divideScalar(FT) : new THREE.Vector3(point[0],point[2]+(p.elevation||0),-point[1]),
                  mount?.quaternion || new THREE.Quaternion().setFromEuler(new THREE.Euler(
                    ...[p.pitch||0,p.rotation||0,p.roll||0].map(v=>v*Math.PI/180),'YXZ')),
                  new THREE.Vector3(...itemScale(p)));
                const delta = matrix(piece,b,mb).multiply(matrix(old,a,ma).invert());
                const normal = new THREE.Matrix3().getNormalMatrix(delta), v = new THREE.Vector3();
                update(piece.id,(x,y,z)=>{v.set(x,z,-y).applyMatrix4(delta);return [v.x,-v.z,v.y];},null,normal);
                continue;
              }
            }
            const wallId = piece.host?.wall || piece.wall;
            const oldWall = wallsBefore.get(old.host?.wall || old.wall), wall = after.walls.find(w => w.id === wallId);
            let angle = (list !== 'items' || piece.object_kind === 'lamp') && oldWall && wall ? Math.atan2(wall.to[1] - wall.from[1], wall.to[0] - wall.from[0])
              - Math.atan2(oldWall.to[1] - oldWall.from[1], oldWall.to[0] - oldWall.from[0])
              + ((old.host?.side === 'right') !== (piece.host?.side === 'right') ? Math.PI : 0) : 0;
            const itemTransform = list === 'items' && piece.object_kind !== 'lamp';
            const scale = itemTransform ? (piece.scale ?? 1) / (old.scale ?? 1) : 1;
            if (itemTransform) angle += ((piece.rotation || 0) - (old.rotation || 0)) * Math.PI / 180;
            const resized = list === 'openings' && !same([old.width, old.sill, old.head], [piece.width, piece.sill, piece.head]);
            if (!a || !b || same(a, b) && !angle && scale === 1 && !resized || parent?.userData.levelKey !== key) continue;
            const c = Math.cos(angle), s = Math.sin(angle);
            update(piece.id, (x, y, z) => {
              let dx = x - a[0], dy = y - a[1], dz = z - a[2];
              if (itemTransform) {
                dx *= scale; dy *= scale;
                dz = (dz - (old.elevation || 0)) * scale + (piece.elevation || 0);
              }
              if (list === 'openings' && oldWall) {
                const axis = direction(oldWall), extra = (dx * axis.x + dy * axis.y) * (piece.width / old.width - 1);
                dx += axis.x * extra; dy += axis.y * extra;
                dz *= (piece.head - piece.sill) / (old.head - old.sill);
              }
              return [b[0] + dx * c - dy * s, b[1] + dx * s + dy * c, b[2] + dz];
            }, null, itemTransform ? new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().makeRotationY(angle)) : null);
          } catch { /* Missing hosts keep their ghost geometry. */ }
        }
      }
      plan = flat; view.plan = flat;
      const postsChanged = [...changedPieces].some(key => twin.pieceBounds.get(key)?.data.kind === 'porch_post');
      const postsOnly = postsChanged && [...changedPieces].every(key => twin.pieceBounds.get(key)?.data.kind === 'porch_post');
      const stairsOnly = changedPieces.size && [...changedPieces].every(key => ['porch_stair','porch_door','porch_fireplace'].includes(twin.pieceBounds.get(key)?.data.kind));
      const slabShape = b => (b.rooms || []).map(r => [r.id, r.level, r.polygon, r.floor_offset_ft, r.flat_ceiling, r.kind, r.state]);
      const openingOnly = (openingWalls.size || gableSections.size) && !postsChanged && !pendingPostCover.has(buildingId)
        && same(slabShape(before), slabShape(after)) && after.walls.length === before.walls.length
        && after.walls.every(w => same([w.from, w.to], [wallsBefore.get(w.id)?.from, wallsBefore.get(w.id)?.to]));
      if (postPreview && postsOnly) pendingPostCover.add(buildingId);
      else if (!structural && (!stairsOnly && changedPieces.size || pendingPostCover.has(buildingId))) {
        // Recutting a wall cannot change floor/ceiling cover. Retain the cold
        // snapshot: resampling already-batched slabs changes weather values at
        // boundary vertices (including roofs) on the real house fixture.
        const coverChanged = !same(slabShape(before), slabShape(after)) || postsChanged || pendingPostCover.has(buildingId);
        if (!openingOnly && coverChanged) refreshSlabCover(twin.root, flat, twin.roofSurfaces, buildingId,
          {postsOnly: postsOnly || !changedPieces.size && pendingPostCover.has(buildingId)});
        const nextCover = openingOnly && !coverChanged && twin.skyCover ? twin.skyCover : createSkyCover(flat, twin.roofSurfaces, twin.skyCover);
        const sameCover = nextCover.key === twin.skyCover.key;
        twin.skyCover = nextCover;
        const itemsOnly = changedPieces.size && [...changedPieces].every(key => twin.pieceBounds.get(key)?.data.kind === 'item');
        // A batch or a preview overtaking an import may also move an occluder.
        // Only an unchanged cover lets us restrict weather to the patched meshes.
        if (itemsOnly && sameCover) {
          // Item placement does not change cover. Keep its immediate preview
          // exposure by visiting only the moved owner's meshes.
          const objects = new Set([...changedPieces].flatMap(key => twin.pieces.get(key) || []));
          for (const object of objects) writeWeatherOpen(object, twin.skyCover);
        } else if (!openingOnly || !sameCover) {
          const root = twin.root, cover = twin.skyCover, version = revision;
          // Without idle callbacks a dry/neutral view never asks for the wet
          // graph. Keep that unused work lazy rather than delaying its settle.
          const wet = !view.weather?.neutral && (view.weather?.rate > 0 || view.weather?.wetness > 0 || view.weather?.puddles > 0);
          const prepareEdges = !!pendingHouseExposure?.prepareEdges || (postsOnly || pendingPostCover.has(buildingId))
            && (typeof globalThis.requestIdleCallback === 'function' || wet);
          const debt = pendingHouseExposure = {root, cover, prepareEdges};
          pendingYardExposure = {cover};
          const work = (async () => {
            await new Promise(resolve => setTimeout(resolve, 0));
            const complete = await writeWeatherOpenSliced(root, cover, 1, null, {
              exclude: () => yardGroup,
              prepareEdges,
              isCurrent: () => !disposed && version === revision && openingVersions.get(buildingId) === stamp,
              isPaused: () => !!view.isGestureActive?.(),
            });
            if (complete) {
              if (pendingHouseExposure === debt) pendingHouseExposure = null;
              deferYard(flat, version);
              sun.shadow.needsUpdate = true; reflections.request(); render();
            }
          })().finally(() => { exposureJobs.delete(work); });
          exposureJobs.add(work);
        }
        else if (patchedOpeningObjects) {
          for (const object of patchedOpeningObjects) writeWeatherOpen(object, twin.skyCover);
        }
        pendingPostCover.delete(buildingId);
      }
      // A gesture deforms retained buffers in place; the next full rebuild
      // must regenerate this building from its final authoritative record.
      if (twin.buildings?.has(buildingId) && (!keep || postsChanged || structural)) twin.buildings.get(buildingId).model.stale = true;
      for (const line of selectionLines) {
        const key = line.userData.selectionKey;
        if (!changedPieces.has(key)) continue;
        const proxy = twin.pickObjects.get(key), record = twin.pieceBounds.get(key);
        if (!proxy) continue;
        line.geometry.dispose();
        const room = line.userData.roomOutline && after.rooms.find(r => r.id === record.data.pieceId);
        const z = roomFloor(after.levels.find(l => l.id === room?.level), room) + .04;
        line.geometry = room ? new THREE.BufferGeometry().setFromPoints([...room.polygon, room.polygon[0]]
          .map(p => new THREE.Vector3(p[0], z, -p[1]))) : new THREE.EdgesGeometry(proxy.geometry);
      }
      pieceVisibility?.apply(scene);
      if (postTopology || patchedOpeningObjects) paintSelection({ renderNow: false }); else focusStyle.refreshRanges(changedPieces);
      invalidateSelectionBounds();
      sun.shadow.needsUpdate = true; reflections.request(); render();
      el.dispatchEvent(new CustomEvent('twinlevelrebuilt', { detail: { buildingId, levelId } }));
    },
    // Opening models and outlines still being installed belong to the plan object they were started for.
    openingsSettled() { return Promise.allSettled([...openingJobs]); },
    async finishOpeningPreview(buildingId = null) {
      const ids = buildingId === null ? [...ghostOpeningPreviews] : [buildingId];
      await Promise.all(ids.map(async id => {
        if (!ghostOpeningPreviews.has(id) || disposed) return;
        const stamp = openingVersions.get(id);
        const pending = ghostOpeningJobs.get(id) || rebuildWork;
        if (pending) {
          await pending;
          // A second release can wait for the old build, but a new live frame
          // must wait for its own release rather than starting a build here.
          if (openingVersions.get(id) === stamp && ghostOpeningPreviews.has(id))
            await view.finishOpeningPreview(id);
          return;
        }
        const nextPlan = plan;
        const previewCurrent = () => openingVersions.get(id) === stamp && plan === nextPlan;
        const work = view.refreshBuildings([id], nextPlan, { previewCurrent }).finally(() => {
          ghostOpeningJobs.delete(id); openingJobs.delete(work);
        });
        ghostOpeningJobs.set(id, work); openingJobs.add(work);
        await work;
      }));
    },
    refreshBuildings(ids, nextPlan = plan, { previewCurrent = null } = {}) {
      for (const id of ids) {
        const building = twin?.buildings?.get(id);
        if (building) building.model.stale = true;
      }
      return view.rebuild(nextPlan, { yardLater: true, previewCurrent });
    },
    async settle(nextPlan, { buildingId = null, levelId = null, touched = null, selection = null, timing = null, op = null } = {}) {
      // Register before the first await, including opening/exposure waits. If
      // a late rebuild is already building, reject its old-plan adoption and
      // let it release its resources before applying the user's edit.
      settling++;
      lateOpeningAbort?.abort();
      try {
      if (lateOpeningWork) await lateOpeningWork.catch(() => {});
      if (openingJobs.size || exposureJobs.size) await Promise.all([...openingJobs, ...exposureJobs]);
      const beforePlan = pendingItemPlans.size || pendingStructurePlans.size
        ? {...plan, buildings: plan.buildings.map(b => pendingStructurePlans.get(b.id) || pendingItemPlans.get(b.id) || b)} : plan;
      const key = value => JSON.stringify(value, (_name, item) => item && typeof item === 'object' && !Array.isArray(item)
        ? Object.fromEntries(Object.keys(item).filter(k => k !== 'src').sort().map(k => [k, item[k]])) : item);
      const same = (a, b) => key(a) === key(b);
      const deformable = new Set(['at', 'wall', 'host', 'offset', 'position', 'width', 'sill', 'head']);
      const hostedShape = b => ['openings', 'items', 'anchors'].map(list => (b[list] || [])
        .map(p => ({ ...Object.fromEntries(Object.entries(renderRecord(p)).filter(([k]) => !deformable.has(k))
          .sort(([a], [b]) => a.localeCompare(b))),
          ...(list === 'items' && p.object_kind === 'lamp' ? { __hostKind: p.host?.wall ? 'wall' : p.host?.ceiling ? 'ceiling' : 'other' } : {}) }))
        .sort((a, b) => String(a.id).localeCompare(String(b.id))));
      const columnKey = rows => JSON.stringify(rows.map(p => [p.id,(p.columns || []).map((c,i) => [postRef(p,i),c.at,c.size])]));
      const previous = new Map((beforePlan.buildings || []).map(b => [b.id, b]));
      const onLevel = (b, list, id) => (b[list] || []).filter(p =>
        (p.level || b.walls?.find(w => w.id === (p.wall || p.host?.wall))?.level
          || b.rooms?.find(r => r.id === (p.host?.floor ?? p.host?.ceiling))?.level
          || b.roofs?.find(r => r.id === p.host?.roof)?.level
          || b.levels?.[0]?.id) === id);
      const ids = list => list.map(p => p.id).sort();
      const changed = [], structuralPatches = new Map(), rebased = new Map(), groundPatches = new Set();
      // Drainage verification visits each run/spout only in its building.
      const partitionGutters = placement => {
        const slices = new Map(), runBuildings = new Map();
        for (const run of placement?.runs || []) {
          if (!slices.has(run.building)) slices.set(run.building, {runs: [], spouts: []});
          slices.get(run.building).runs.push(run); runBuildings.set(run.id, run.building);
        }
        for (const spout of placement?.spouts || []) slices.get(runBuildings.get(spout.run))?.spouts.push(spout);
        return slices;
      };
      const emptyGutters = {runs: [], spouts: []}, previousGutters = partitionGutters(twin.gutters);
      let nextGutters = null, nextGuttersByBuilding = null;
      const ensureGutters = () => {
        if (!nextGutters) {
          nextGutters = gutterPlacement(nextPlan);
          nextGuttersByBuilding = partitionGutters(nextGutters);
        }
        return nextGutters;
      };
      const gutterSlices = id => [previousGutters.get(id) || emptyGutters, nextGuttersByBuilding.get(id) || emptyGutters];
      const siteGuttersChanged = GUTTER_SITE_FIELDS.some(field => !same(beforePlan.site?.[field], nextPlan.site?.[field]));
      if (siteGuttersChanged && (planHasGutters(beforePlan) || planHasGutters(nextPlan))) ensureGutters();
      let rebuild = ghostOpeningPreviews.size > 0 || previous.size !== (nextPlan.buildings || []).length || !same(beforePlan.materials, nextPlan.materials)
        || fixtureModelsKey(beforePlan, kit, tier, {viewing: !editor, looks:twin.looks}) !== fixtureModelsKey(nextPlan, kit, tier, {viewing: !editor, looks:twin.looks});
      for (const after of nextPlan.buildings || []) {
        const before = previous.get(after.id);
        const pending = pendingStructureScopes.get(after.id);
        let structural = before && unionStructureScopes(resolveStructureScope(before, after, pending), pending?.preview ? null : pending);
        if (before) {
          const delta = buildingBase(nextPlan, after) - buildingBase(beforePlan, before);
          // Compare the same building record against both sites: topology is
          // already handled by resolveStructureScope, while grade can change
          // foundation/footing geometry without changing the building record.
          // Drainage is proved separately below. Supplying empty slices keeps
          // this same-record comparison about ground/support geometry only.
          const siteGroundChanged = siteGuttersChanged
            && buildingKey(beforePlan, after, kit, tier, {gutters: emptyGutters}) !== buildingKey(nextPlan, after, kit, tier, {gutters: emptyGutters});
          if (delta || siteGroundChanged) {
            groundPatches.add(after.id);
            structural = unionStructureScopes(structural, groundStructureScope(before, after));
            if (delta) rebased.set(after.id, delta);
          }
          if (siteGuttersChanged && nextGutters && !same(...gutterSlices(after.id))) {
            // Site receivers can swivel a distant elbow. Include all porch
            // mounts and roof owners, then prove their complete cold drainage.
            const roofs = new Set([before, after].flatMap(b => (b.roof?.sections || []).map(s => s.id)));
            structural = unionStructureScopes(structural, groundStructureScope(before, after), structurePatch(before, after, {roofs}));
          }
        }
        if (!structural && generatedPorches.get(after.id) !== porchGeometry(after)) {
          rebuild = true;
          // Preview deforms do not regenerate screens, foundations or gutter
          // mounts. Invalidate only this building's retained generation.
          if (twin?.buildings?.has(after.id)) twin.buildings.get(after.id).model.stale = true;
        }
        const priorColumns=generatedColumns.get(after.id) || [], posts=allPorches(after);
        if(!structural && columnKey(priorColumns)!==columnKey(posts)) {
          const oldIds=priorColumns.flatMap(p=>(p.columns || []).map((c,i)=>postRef(p,i))).sort();
          const newIds=posts.flatMap(p=>(p.columns || []).map((c,i)=>postRef(p,i))).sort();
          let regenerate=!same(oldIds,newIds);
          const postGeometry=twin?.buildings.get(after.id)?.model.postGeometry;
          const oldRows=postGeometry?.screenRows(priorColumns), nextRows=postGeometry?.screenRows(posts);
          for(const porch of posts) {
            const old=priorColumns.find(p=>p.id===porch.id), model=postGeometry?.get(porch.id);
            if(old && model && model.screenKey(old,oldRows)!==model.screenKey(porch,nextRows))regenerate=true;
            const level=after.rooms.find(r=>r.id===porch.id)?.level || porch.level || after.levels[0]?.id;
            const shown=allPorches(previous.get(after.id) || {}).find(p=>p.id===porch.id);
            if(level && (!same(shown?.columns,porch.columns) || pendingPostCover.has(after.id)) && !changed.some(c=>c.buildingId===after.id && c.levelId===level))changed.push({buildingId:after.id,levelId:level});
          }
          ensureGutters();
          if(!same(nextGutters,twin.gutters))regenerate=true;
          if(regenerate) {
            rebuild=true;
            if(twin?.buildings.has(after.id))twin.buildings.get(after.id).model.stale=true;
          }
        }
        if (!before || !same(ids(before.levels || []), ids(after.levels || []))) { rebuild = true; continue; }
        if (!structural && !same(gableOpenings(before), gableOpenings(after))) rebuild = true;
        if (structural) {
          if (!structural.fallback) {
            ensureGutters();
            const [oldDrainage, newDrainage] = gutterSlices(after.id);
            if (groundPatches.has(after.id) && !structureGuttersCovered(oldDrainage, newDrainage, before, after, structural, {buildingOnly: true})) {
              // Spouts reach ground and share their roof owners. Recut those
              // owners if grade changes placement, then prove coverage.
              const roofs = new Set([before, after].flatMap(b => (b.roof?.sections || []).map(s => s.id)));
              structural = unionStructureScopes(structural, structurePatch(before, after, {roofs}));
            }
            if (!structureGuttersCovered(oldDrainage, newDrainage, before, after, structural, {buildingOnly: true})) structural.fallback = 'unscoped gutter dependencies';
          }
          // Old drag debt cannot swallow an unrelated edit. These records have
          // their own deform/recut paths; regenerate selectively if the union
          // cannot own their complete result.
          const uncovered = ['openings', 'items', 'anchors', 'fixtures'].some(list => {
            const old = new Map((before[list] || []).map(p => [p.id, p]));
            const next = new Map((after[list] || []).map(p => [p.id, p]));
            return [...new Set([...old.keys(), ...next.keys()])].some(id =>
              !same(old.get(id), next.get(id)) && !structural.owners.has(id));
          });
          const unscopedOpening = [...changedOpeningWalls(before, after)].some(id => !structural.walls.has(id));
          if (uncovered || unscopedOpening || !structurePorchesCovered(before, after, structural)) structural.fallback ||= 'changes outside structural scope';
          structuralPatches.set(after.id, structural);
          if (structural.fallback) rebuild = true;
        }
        // Changes outside the deformable level records still need the complete
        // generator (roofs, placement, materials, fixtures, and so on).
        const withoutPosts = record => { const {columns,...porch} = renderRecord(record); return porch; };
        const fixed = b => Object.fromEntries(Object.entries(b).filter(([k]) => !['walls', 'rooms', 'openings', 'anchors', 'items', 'joints', ...(structural ? ['porch', 'porches', 'porches_detail', 'roof', 'roofs'] : [])].includes(k)).map(([k,v])=>[k,['porches','porches_detail'].includes(k) ? v.map(withoutPosts) : k==='porch' && v ? withoutPosts(v) : k==='levels' && structural ? v.map(({outline,footprint,...l})=>l) : v]));
        if (!same(fixed(before), fixed(after))) rebuild = true;
        // Only these placement/size fields can be deformed. Model, asset,
        // finishes and any future shape fields need selective regeneration.
        if (!structural && !same(hostedShape(before), hostedShape(after))) rebuild = true;
        const openingWalls = changedOpeningWalls(before, after);
        if (openingWalls.size && openingPatchHasGhost(before, after, openingWalls)) rebuild = true;
        for (const level of after.levels || []) {
          for (const list of ['walls', 'rooms', 'openings'])
            if (!structural && !same(ids(onLevel(before, list, level.id)), ids(onLevel(after, list, level.id)))) rebuild = true;
          const lists = ['walls', 'rooms', 'openings', 'anchors', 'items'];
          if (lists.some(list => !same(onLevel(before, list, level.id), onLevel(after, list, level.id))))
            changed.push({ buildingId: after.id, levelId: level.id });
        }
      }
      // Each scoped building proves its own drainage. A changed run in a
      // building with no scope must still take the named fallback; scoping
      // one building cannot silently excuse a neighbour's changed spout.
      if (nextGutters && (siteGuttersChanged || structuralPatches.size)) for (const after of nextPlan.buildings || []) {
        const before = previous.get(after.id);
        if (!before || structuralPatches.has(after.id)) continue;
        if (!structureGuttersCovered(...gutterSlices(after.id), before, after,
            {roofs: new Set(), porches: new Set()}, {buildingOnly: true})) {
          structuralPatches.set(after.id, unionStructureScopes({fallback: 'unscoped gutter dependencies'}));
          rebuild = true;
        }
      }
      // Selection shapes from the scene tools and direct callers are both used.
      const selectedBuilding = selection?.buildingId ?? selection?.building ?? buildingId;
      const selectedId = selection?.pieceId ?? selection?.id;
      const oldWall = previous.get(selectedBuilding)?.walls?.find(w => w.id === selectedId);
      const newBuilding = nextPlan.buildings?.find(b => b.id === selectedBuilding);
      if (oldWall && !newBuilding?.walls?.some(w => w.id === selectedId)) {
        const midpoint = oldWall.from.map((v, i) => (v + oldWall.to[i]) / 2);
        const replacement = newBuilding?.walls?.find(w => {
          if (w.level !== oldWall.level) return false;
          const dx = w.to[0] - w.from[0], dy = w.to[1] - w.from[1], length2 = dx * dx + dy * dy;
          const t = length2 ? Math.max(0, Math.min(1, ((midpoint[0] - w.from[0]) * dx + (midpoint[1] - w.from[1]) * dy) / length2)) : 0;
          return Math.hypot(midpoint[0] - w.from[0] - t * dx, midpoint[1] - w.from[1] - t * dy) <= .05;
        });
        selection = replacement ? { ...selection, [selection.pieceId !== undefined ? 'pieceId' : 'id']: replacement.id } : null;
      }
      if (rebuild) {
        for (const id of structuralPatches.keys()) if (twin?.buildings.has(id)) twin.buildings.get(id).model.stale = true;
        // rebuild owns the single bake restart on this path.
        const shownPlan = plan;
        let result;
        try { result = await view.rebuild(nextPlan, { yardLater: true, timing, previewCurrent: () => plan === shownPlan }); }
        catch (error) { if (plan === shownPlan) heldSeats = plan; throw error; }
        // A wrapper that drops rebuild's result falls back to the plan check.
        if (result?.adopted === false || !result && plan !== nextPlan) return {path: 'superseded', selection, buildings: []};
        return { path: 'rebuild', selection, buildings: [], fallbacks: Object.fromEntries([...structuralPatches].filter(([, scope]) => scope.fallback).map(([id, scope]) => [id, scope.fallback])) };
      }
      const version = ++revision;
      view.yardSettling = false; view.yardError = null;
      view.houseSettling = !!structuralPatches.size || !!pendingHouseExposure;
      try {
      // Generate off-scene once on release, including equal-plan kept releases.
      // Never feed already stretched buffers back into the cold builders.
      if (structuralPatches.size) {
        const shownPlan = plan;
        const patches = [];
        // Placement reads the complete site and neighbouring buildings. Feed
        // that same cold snapshot to each scoped generator, as buildTwin does.
        ensureGutters();
        const stamps = new Map([...structuralPatches.keys()].map(id => [id, openingVersions.get(id)]));
        const current = () => !disposed && version === revision && plan === shownPlan
          && !view.isGestureActive?.() && [...stamps].every(([id, stamp]) => openingVersions.get(id) === stamp);
        let pieceHostMeshes;
        for (const [id, scope] of structuralPatches) {
          const entry = twin.buildings.get(id), after = nextPlan.buildings.find(b => b.id === id);
          const onFireplaceModelLoaded = (fpKey, frameData) => {
            if (disposed || !twin || twin.root?.userData.disposed) return;
            const liveEntry = twin.buildings.get(id);
            if (!liveEntry || liveEntry.model !== entry.model || liveEntry.model.root?.userData.disposed) return;
            liveEntry.model.fireplaceModelFrames ||= new Map();
            twin.fireplaceModelFrames ||= new Map();
            liveEntry.model.fireplaceModelFrames.set(fpKey, frameData);
            twin.fireplaceModelFrames.set(fpKey, frameData);
            const nextKey = effectsKey(plan, { kit, modelFrames: twin.fireplaceModelFrames });
            if (nextKey !== twin.effectsKey) {
              const fresh = buildEffects(plan, { tier, editor, kit, modelFrames: twin.fireplaceModelFrames });
              if (twin.effects) {
                restoreMode();
                twin.effects.group.removeFromParent();
                disposeObject(twin.effects.group);
              }
              if (fresh) {
                twin.root.add(fresh.group);
                writeWeatherOpen(fresh.group, twin.skyCover);
              }
              twin.effects = fresh;
              twin.effectsKey = nextKey;
              applyActiveMode(twin.root);
            }
            render();
          };
          // An item of this patch whose model arrives after the patch is in the scene.
          const onLateItem = install => {
            if (disposed || twin?.buildings.get(id)?.model !== entry.model) return false;
            pieceVisibility?.restore({ keepHiddenPads: true }); restoreSelection(); focusStyle.restore(); restoreMode();
            for (const object of install()) { captureBakeMaterials(object); writeWeatherOpen(object, twin.skyCover); }
            for (const [name, material] of entry.model.materials) if (!twin.materials.has(name)) twin.materials.set(name, material);
            pieceVisibility?.apply(scene); invalidateSelectionBounds(); applyActiveMode(twin.root); paintSelection({ renderNow: false });
            sun.shadow.needsUpdate = true; reflections.request(); render(); return true;
          };
          copyPieceHostChecks(previous.get(id),after);
          const patch = buildStructurePatch(nextPlan, after, scope, kit, tier, {
            showAnchors: !!view.showAnchors, editableLevel: twin.editableLevel, viewing: !editor,
            reuseMaterials: entry.model.materials,
            pieceHostMeshes: scope.childrenOnly ? (pieceHostMeshes ||= pieceRenderMeshIndex(view.scene,{includeHidden:true})) : null,
            gutters: nextGutters,
            slices: {isCurrent: current},
            onFireplaceModelLoaded,
          });
          patches.push({id, scope, entry, patch, stamp: openingVersions.get(id), onFireplaceModelLoaded, onLateItem});
        }
        try { await Promise.all(patches.map(p => p.patch.ready)); }
        catch (error) {
          // Wait for every builder before disposing borrowed materials. One
          // failed patch must not leak roots or leave debt to retry forever.
          await Promise.allSettled(patches.map(p => p.patch.ready));
          for (const {entry, patch} of patches) patch.discard ? patch.discard() : disposeObject(patch.root, {keepMaterials: new Set(entry.model.materials.values())});
          if (!current())
            return {path: 'superseded', selection, buildings: []};
          for (const {id, entry} of patches) {
            entry.model.stale = true;
            // A newer preview must still compare with the cold generation if
            // it supersedes this fallback. Keep only stretched preview debt;
            // roof-expanded readers must not become topology on the next settle.
            // Hosted items alone stretch nothing, and a lamp's record says which seat it still needs.
            const debt = unionStructureScopes(
              structurePreview(pendingStructurePlans.get(id) || previous.get(id), nextPlan.buildings.find(b => b.id === id)),
              pendingStructureScopes.get(id));
            if (!debt) continue;
            if (!pendingStructurePlans.has(id)) pendingStructurePlans.set(id, previous.get(id));
            pendingStructureScopes.set(id, debt);
          }
          console.error('Structural patch failed; regenerating affected buildings', error);
          let result;
          try { result = await view.rebuild(nextPlan, {yardLater: true, timing, previewCurrent: () => plan === shownPlan}); }
          catch (error) {
            // Drop the failed plan's debt, or it would be retried forever. A newer gesture owns its own.
            if (plan === shownPlan && [...stamps].every(([id, stamp]) => openingVersions.get(id) === stamp)) {
              for (const {id} of patches) {
                pendingStructurePlans.delete(id); pendingStructureScopes.delete(id); resolvedStructureScopes.delete(id); pendingItemPlans.delete(id);
                pendingPostCover.delete(id);
              }
              heldSeats = plan;
            }
            throw error;
          }
          if (result?.adopted === false || !result && plan !== nextPlan) return {path: 'superseded', selection, buildings: []};
          return {path: 'rebuild', selection, buildings: []};
        }
        if (!current() || patches.some(p => p.patch.cancelled)
            || patches.some(p => openingVersions.get(p.id) !== p.stamp)) {
          for (const {entry, patch} of patches) patch.discard ? patch.discard() : disposeObject(patch.root, {keepMaterials: new Set(entry.model.materials.values())});
          return {path: 'superseded', selection, buildings: []};
        }
        // Retain the preview's focus/unlit presentation throughout generation.
        // Restore canonical materials only for the short installation step.
        pieceVisibility?.restore({ keepHiddenPads: true }); restoreSelection(); focusStyle.restore(); restoreMode();
        const allChildrenOnly = [...structuralPatches.values()].every(scope => scope.childrenOnly);
        const childPatchedObjects = [];
        for (const {id, scope, entry, patch, onFireplaceModelLoaded, onLateItem} of patches) {
          if (rebased.has(id)) {
            // A building has independent roof/gable/light domains and one
            // local placement child per level. Move each exactly once; patch
            // geometry below is already expressed in that same local frame.
            const delta = rebased.get(id);
            const domains = new Set([...Object.values(entry.domains).flat(),
              ...Object.values(entry.model.groups.levels).flatMap(g => g.children)]);
            for (const group of domains) {
              group.position.y += delta;
              if (!group.matrixAutoUpdate) group.updateMatrix();
            }
            if (sheet && sheetSpec?.buildingId === id) sheet.elevationFt += delta;
            const after = nextPlan.buildings.find(b => b.id === id), base = buildingBase(nextPlan, after);
            for (const level of after.levels) {
              const key = `${id}:${level.id}`;
              twin.levelElevations[key] = entry.model.levelElevations[key] = base + level.elevation;
            }
          }
          const keys = new Set([...(patch.structureOwners || scope.owners)].map(owner => `${id}:${owner}`));
          const objects = installOpeningPatch(entry.model, patch, keys, {domains: entry.domains, onFireplaceModelLoaded, onLateItem});
          installPatchCover(twin.roofSurfaces.get(id), patch.roofSurfaces.get(id), keys);
          if (patch.openingRoofContexts?.has(id)) {
            (entry.model.openingRoofContexts ||= new Map()).set(id, patch.openingRoofContexts.get(id));
          }
          if (patch.fireplaceModelFrames) {
            twin.fireplaceModelFrames ||= new Map();
            entry.model.fireplaceModelFrames ||= new Map();
            for (const key of keys) { entry.model.fireplaceModelFrames.delete(key); twin.fireplaceModelFrames.delete(key); }
            for (const [k, v] of patch.fireplaceModelFrames) { entry.model.fireplaceModelFrames.set(k, v); twin.fireplaceModelFrames.set(k, v); }
          }
          for (const [name, material] of patch.materials) { entry.model.materials.set(name, material); twin.materials.set(name, material); }
          for (const object of objects) {
            captureBakeMaterials(object);
            if (allChildrenOnly) childPatchedObjects.push(object);
          }
          entry.model.stale = true;
          pendingStructurePlans.delete(id); pendingStructureScopes.delete(id); resolvedStructureScopes.delete(id); pendingItemPlans.delete(id);
          pendingPostCover.delete(id);
          patch.discard ? patch.discard() : disposeObject(patch.root, {keepMaterials: new Set([...entry.model.materials.values(), ...twin.materials.values()])});
        }
        if (allChildrenOnly) {
          for (const object of childPatchedObjects) writeWeatherOpen(object, twin.skyCover);
        } else {
          twin.skyCover = createSkyCover(nextPlan, twin.roofSurfaces, twin.skyCover);
          twin.gutters = nextGutters;
          // The yard (and its neutral bake copy) pays its cover debt in deferYard.
          const prepareEdges = !!pendingHouseExposure?.prepareEdges || [...structuralPatches.values()].some(scope => scope.porches.size)
            && (typeof globalThis.requestIdleCallback === 'function' || !view.weather?.neutral
              && (view.weather?.rate > 0 || view.weather?.wetness > 0 || view.weather?.puddles > 0));
          pendingHouseExposure = {root: twin.root, cover: twin.skyCover, prepareEdges};
          pendingYardExposure = {cover: twin.skyCover};
          reflections.rebuild(nextPlan, twin.root);
        }
      }
      // Each level compares against the same shown plan; rebuildLevel updates
      // plan itself, so restore that baseline between synchronous deforms.
      for (const change of changed) {
        if (structuralPatches.has(change.buildingId)) continue;
        plan = beforePlan;
        const after = nextPlan.buildings.find(b => b.id === change.buildingId);
        // Hosts may move without changing a hosted record. Visit the level's
        // hosted pieces as well as the hinted ids; rebuildLevel skips equals.
        const hint = Object.fromEntries(['walls', 'rooms', 'openings', 'anchors', 'items'].map(list => [list,
          [...new Set([...(change.buildingId === buildingId && change.levelId === levelId ? touched?.[list] || [] : []),
            ...onLevel(after, list, change.levelId).map(p => p.id)])]]));
        view.rebuildLevel(change.buildingId, change.levelId, nextPlan, hint, { keep: true });
      }
      if (openingJobs.size || exposureJobs.size) await Promise.all([...openingJobs, ...exposureJobs]);
      plan = acceptedPlan = nextPlan; view.plan = nextPlan; syncStage(plan); wakeHeldModels();
      restoreMode();
      applyYardLook(yardGroup, plan); syncStage(plan); applyWaterLook(yardGroup, plan); render();
      const nextEffectsKey = effectsKey(nextPlan, { kit, modelFrames: twin?.fireplaceModelFrames });
      const effectsChanged = !!twin && nextEffectsKey !== twin.effectsKey;
      if (effectsChanged) {
        const effects = buildEffects(nextPlan, { tier, editor, kit, modelFrames: twin?.fireplaceModelFrames });
        if (twin.effects) {
          // Dispose owned lit materials, never Unlit or view-mode replacements.
          restoreMode();
          twin.effects.group.removeFromParent();
          disposeObject(twin.effects.group);
        }
        if (effects) {
          twin.root.add(effects.group);
          // Match buildTwin's adoption: new effect meshes need exposure too.
          writeWeatherOpen(effects.group, twin.skyCover);
        }
        twin.effects = effects;
        twin.effectsKey = nextEffectsKey;
      }
      generatedPorches = new Map(nextPlan.buildings.map(b => [b.id, porchGeometry(b)]));
      generatedColumns=new Map(nextPlan.buildings.map(b=>[b.id,structuredClone(allPorches(b))]));
      pieceVisibility?.apply(scene);
      invalidateSelectionBounds();
      applyActiveMode(twin.root);
      warmViewMode(state.viewMode);
      paintSelection();
      view.ready = !disposed && !!twin;
      const stripGrassBlades = s => {
        if (!s?.look) return s || null;
        const { type, cut, scale, fuzz, variation, density, seed, blades_near_ft, blades_far_ft, blades_per_sqft, width_mm, ...rest } = s.look.lawn || {};
        const look = { ...s.look };
        if (Object.keys(rest).length) look.lawn = rest; else delete look.lawn;
        const site = { ...s };
        if (Object.keys(look).length) site.look = look; else delete site.look;
        return site;
      };
      const sameExtraTop = () => {
        const keys = new Set([...Object.keys(beforePlan || {}), ...Object.keys(nextPlan || {})]);
        for (const k of keys) {
          if (k === 'buildings' || k === 'materials' || k === 'site') continue;
          if (beforePlan?.[k] !== nextPlan?.[k] && !same(beforePlan?.[k], nextPlan?.[k])) return false;
        }
        return true;
      };
      const grassBladesOnly = !changed.length && !effectsChanged && sameExtraTop()
        && same(stripGrassBlades(beforePlan?.site), stripGrassBlades(nextPlan?.site));
      if (!grassBladesOnly) { sun.shadow.needsUpdate = true; reflections.request(); }
      if (effectsChanged) render();
      if (pendingHouseExposure) {
        // Accept geometry and plan together before yielding: a new preview
        // deforms this baseline rather than the old plan.
        render();
        const debt = pendingHouseExposure, {root, cover} = debt;
        const stamps = new Map(nextPlan.buildings.map(b => [b.id, openingVersions.get(b.id)]));
        await new Promise(resolve => setTimeout(resolve, 0));
        if (!await writeWeatherOpenSliced(root, cover, 1, null, {
          exclude: () => yardGroup,
          prepareEdges: debt.prepareEdges,
          isCurrent: () => !disposed && version === revision && plan === nextPlan
            && [...stamps].every(([id, stamp]) => openingVersions.get(id) === stamp),
          isPaused: () => !!view.isGestureActive?.(),
        })) return {path: 'superseded', selection, buildings: []};
        if (pendingHouseExposure === debt) pendingHouseExposure = null;
      }
      deferYard(nextPlan, version);
      startBake();
      return { path: structuralPatches.size || !same(beforePlan.site, nextPlan.site) ? 'patch' : 'deform', siteOnly: !structuralPatches.size, selection, buildings: [...new Set(changed.map(c => c.buildingId))] };
      } finally {
        if (version === revision) {
          view.houseSettling = false;
          if (bakeWaiting && !plantsPending && !view.yardSettling) startBake();
        }
      }
      } finally { settling--; wakeHeldModels(); }
    },
    verifyParity() {
      if (openingJobs.size || exposureJobs.size) return Promise.all([...openingJobs, ...exposureJobs]).then(() => view.verifyParity());
      if (parityWork) return parityWork.catch(() => {}).then(() => view.verifyParity());
      // Released fallback scopes await an authoritative answer; only payable
      // preview work holds readiness. Keep that existing release distinction.
      if (!view.ready || disposed || rebuildWork || view.yardSettling || view.houseSettling || view.hasPendingPreview({release: true}))
        return Promise.resolve({ ok: null, reason: 'The scene is not ready or is rebuilding.' + (view.yardError ? ` Yard error: ${view.yardError.message || view.yardError}` : '') });
      const stamp = revision, shown = plan, sourcePlan = structuredClone(plan), started = performance.now();
      const work = (async () => {
        let cold;
        try {
          const looks = usesLooks ? resolveLooks(sourcePlan, lookKit(), lookStore) : null;
          cold = buildTwin(sourcePlan, kit, tier, { showAnchors: !!view.showAnchors, viewing: !editor, previous: null, looks, bakedHouse });
          addIncompletePieces(cold, sourcePlan);
          const yard = await buildYard(sourcePlan, kit, tier, { viewing: !editor, looks,
            stage: stageForPlan(sourcePlan), previous: null, materials: new Map(), skyCover: cold.skyCover });
          cold.groups.site.add(yard.group);
          await cold.ready;
          if (disposed || stamp !== revision || plan !== shown || rebuildWork || !view.ready || view.yardSettling || view.houseSettling || view.hasPendingPreview({release: true}))
            return { ok: null, reason: 'The scene changed during the check.' };
          const reference = fingerprintScene(cold.root);
          // Suspend presentation without destroying its clones or starting an async
          // repaint. Nothing yields or renders until all exact references are restored.
          pieceVisibility?.restore({ keepHiddenPads: true });
          restoreMode();
          const objects = [], groups = new Map(), visibility = new Map();
          const reveal = (live, base) => {
            if (!live || !base) return;
            visibility.set(live, live.visible); live.visible = base.visible;
          };
          let live;
          try {
            twin.root.traverse(object => {
              if (!object.material) return;
              objects.push([object, object.material]);
              if (object.geometry && !groups.has(object.geometry)) groups.set(object.geometry, object.geometry.groups);
              object.dispatchEvent({ type: 'bakepresentationstart' });
              object.material = faded.get(object) || focusStyle.baseMaterial(object) || selectedMaterials.get(object) || object.material;
            });
            for (const key of Object.keys(twin.groups.levels)) reveal(twin.groups.levels[key], cold.groups.levels[key]);
            for (const domain of ['roof', 'gableFull', 'gableCut']) {
              reveal(twin.groups[domain], cold.groups[domain]);
              for (const child of twin.groups[domain].children)
                reveal(child, cold.groups[domain].children.find(c => c.userData.buildingId === child.userData.buildingId));
            }
            const measure = () => fingerprintScene(twin.root, { skip: object => object.userData.kind === 'sheet' });
            live = viewing ? viewing.neutralPresentation(measure) : measure();
          } finally {
            for (const [object] of objects) object.dispatchEvent({ type: 'bakepresentationend' });
            for (const [object, material] of objects) object.material = material;
            for (const [geometry, saved] of groups) geometry.groups = saved;
            for (const [object, visible] of visibility) object.visible = visible;
            applyActiveMode(twin.root);
            pieceVisibility?.apply(scene);
          }
          const diffs = diffFingerprints(reference, live);
          return { ok: !diffs.length, diffs, ms: performance.now() - started };
        } finally {
          if (cold) {
            const materials = new Set(twin?.materials.values()), geometries = new Set();
            // Cached imports and plant resources may be shared even on a cold build.
            scene.traverse(o => {
              if (o.geometry) geometries.add(o.geometry);
              for (const m of [].concat(o.material || [], faded.get(o) || [], focusStyle.baseMaterial(o) || [])) {
                materials.add(m); if (m.userData?.unlitSource) materials.add(m.userData.unlitSource);
              }
            });
            for (const m of yardGroup?.userData.materials?.values() || []) materials.add(m);
            release(cold, materials, geometries);
          }
        }
      })();
      parityWork = work.then(result => {
        if (result.ok !== null) result.ms = performance.now() - started;
        return result;
      }).finally(() => { parityWork = null; });
      return parityWork;
    },
    syncBake() {
      if (disposed) return;
      const active = view.bake?.active?.(), text = editor ? editorBakeText(plan) : planText(plan);
      if (active && bakeSignature === text) return;
      // Who made a change is not baked: the running bake keeps what it read and built, for the new plan.
      if (active && samePlacing(view.bakePlan, plan) && view.bake.adopt?.(plan)) bakeSignature = text;
      else startBake();
    },
    rebuild(nextPlan, { preserveYard = false, timing = null, yardLater = false, force = false, previewCurrent = null, waitSignal = null } = {}) {
      const looks = usesLooks ? resolveLooks(nextPlan, lookKit(), lookStore) : null;
      if (usesLooks && lookPlan !== nextPlan) void requestLooks(nextPlan);
      const work = (async () => {
      const version = ++revision; view.ready = false; view.houseSettling = false;
      pendingHouseExposure = null;
      pendingYardExposure = null;
      resolvedStructureScopes.clear();
      view.yardSettling = false; view.yardError = null;
      const lampWarmups = lightingHandover?.replaceScene();
      let changedScene = false, releaseViewing;
      try {
      const detail = timing?.detail;
      const stopBake = editSpan(detail, 'bake_stop');
      view.bake?.stop({replacing:true});
      stopBake();
      pieceVisibility?.restore({ keepHiddenPads: true });
      let next;
      try { next = buildTwin(nextPlan, kit, tier, { showAnchors: !!view.showAnchors, viewing: !editor, previous: force ? null : twin, timing, looks, bakedHouse }); }
      finally { pieceVisibility?.apply(scene); }
      next.looks = looks;
      const reuseYard = !!yardGroup && (preserveYard || yardGroup.userData.yardKey === yardKey(nextPlan, kit, tier, { viewing: !editor, stage:stageForPlan(nextPlan), looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse }));
      if (timing) timing.yard_reused = reuseYard;
      const yardMaterials = reuseYard ? yardGroup?.userData.materials : new Map(yardGroup?.userData.materials);
      const keepMaterials = expandKeepMaterials([...(yardMaterials?.values() || []), ...(twin?.materials.values() || [])]);
      next.editableLevel = null;
      try {
        const stopBatch = editSpan(detail, 'batch');
        addIncompletePieces(next, nextPlan);
        stopBatch();
        if (!reuseYard && !yardLater) {
          const stopYard = editSpan(detail, 'yard');
          const yard = await buildYard(nextPlan, kit, tier, { viewing: !editor, looks, stage:stageForPlan(nextPlan), bakedPlantCards: bakedHouse, livePlantCards, bakedHouse, materials: yardMaterials, timing: detail, previous: yardGroup, skyCover: next.skyCover, renderer: renderer3, compileAsync: compileFor, drawPlantCards, canPrebake: () => !disposed && view.ready && !compiling, onFireplaceModelLoaded: (id,data) => {next.fireplaceModelFrames.set(id,data);next.refreshFireplaceEffects?.(nextPlan);}, notify: () => { if (!disposed) render(); } }); next.groups.site.add(yard.group);
          stopYard();
          next.yardGroup = yard.group;
        }
        const stopAssets = editSpan(detail, 'assets');
        if (waitSignal) {
          let stop;
          try {
            await Promise.race([next.ready, new Promise(resolve => {
              stop = resolve;
              if (waitSignal.aborted) resolve();
              else waitSignal.addEventListener('abort', stop, {once:true});
            })]);
          } finally { waitSignal.removeEventListener('abort', stop); }
        } else await next.ready;
        stopAssets();
      } catch (error) { release(next, keepMaterials); throw error; }
      if (disposed || version !== revision || previewCurrent && !previewCurrent()) { release(next, keepMaterials); return {adopted: false}; }
      next.yardGroup?.userData.adoptParts?.();
      // Both caches now own exactly the resources surviving the accepted build.
      const keepAfter = expandKeepMaterials([...((next.yardGroup || yardGroup)?.userData.materials?.values() || []), ...next.materials.values()]);
      if (timing) {
        timing.yard_reused_parts = reuseYard ? Object.keys(yardGroup?.userData.yardPartKeys || {}) : next.yardGroup?.userData.yardReusedParts || [];
        timing.yard_rebuilt_parts = reuseYard ? [] : next.yardGroup?.userData.yardRebuiltParts || [];
      }
      const levelsToRestore = visibleLevels && [...visibleLevels];
      const savedView = !editor && view.levels ? view.saveView() : null;
      const faintToRestore = [...new Set([...faded.keys()].map(o => {
        for (let p = o; p; p = p.parent) if (p.userData.levelKey) return p.userData.levelKey;
        return null;
      }).filter(Boolean))];
      restoreSelection(); restoreFloors();
      // The underlay owns its image independently of the rebuilt geometry.
      // Detach before releasing the old scene, then place the same object.
      // Keep the old fade programs referenced until the next geometry has
      // adopted them. Ordinary terrain edits must not delete/recreate shaders.
      const stopDispose = editSpan(detail, 'dispose');
      lampWarmups?.holdPicture();
      firstHiddenLook = null;
      releaseViewing = retireViewing();
      changedScene = true;
      bakedViewer?.clear();
      next.adoptBuildings();
      sheet?.object?.removeFromParent();
      if (!next.yardGroup && yardGroup) {
        yardGroup.removeFromParent(); next.groups.site.add(yardGroup); next.yardGroup = yardGroup;
      }
      if (twin) { scene.remove(twin.root); release(twin, keepAfter); }
      stopDispose();
      yardGroup = next.yardGroup;
      yardGroup?.userData.showNeighbourhood?.(neighbourhoodReady);
      twin = next; plan = acceptedPlan = nextPlan; scene.add(twin.root); wakeHeldModels();
      // A model that is still loading is placed in the building as it stands when it arrives.
      for (const [id, { model }] of twin.buildings || []) if (model.pendingItems) Object.assign(model.pendingItems, { building: () => plan.buildings.find(b => b.id === id), hold: holdModel });
      for (const [id, {model}] of twin.buildings || []) if (model.pendingOpenings) {
        model.pendingOpenings.changed = () => queueLateOpenings(id, model);
        queueLateOpenings(id, model);
      }
      if (reuseYard ? !preserveYard : !yardLater) yardPlan = nextPlan;
      applyYardLook(yardGroup, plan); applyWaterLook(yardGroup, plan);
      generatedPorches = new Map(nextPlan.buildings.map(b => [b.id,porchGeometry(b)]));
      generatedColumns = new Map(nextPlan.buildings.map(b => [b.id,structuredClone(allPorches(b))]));
      pendingPostCover.clear();
      pendingItemPlans.clear();
      pendingStructurePlans.clear();
      pendingStructureScopes.clear();
      pendingOpeningWalls.clear(); pendingGableSections.clear(); ghostOpeningPreviews.clear();
      freezeViewerMatrices(twin, {editor});
      // A roof edit can reuse the entire yard. Its cover still follows the
      // accepted building geometry, including furniture and pool features.
      if (yardGroup) writeWeatherOpen(yardGroup, twin.skyCover);
      // Read-only legacy property access for P0 embeds, never enumerable scene
      // keys and never a resolution when two buildings share the level name.
      view.groups = { ...twin.groups, levels: new Proxy(twin.groups.levels, { get(target, key) {
        if (typeof key !== 'string' || key in target) return target[key];
        const matches = Object.keys(target).filter(id => id.endsWith(':' + key));
        return matches.length === 1 ? target[matches[0]] : undefined;
      } }) };
      view.roomLights = twin.roomLights; view.plan = plan; syncStage(plan);
      // Cars retain their own models outside the building/yard groups. Refresh
      // their record keys on adoption, including a rebuild of the same plan.
      view.cars?.update();
      view.mowers?.update();
      // Register originals before unlit/viewing presentation swaps their materials.
      reflections.rebuild(plan, twin.root);
      const points = (plan.buildings || []).flatMap(b => {
        const angle = (b.rotation || 0) * Math.PI / 180, c = Math.cos(angle), s = Math.sin(angle);
        // Before any walls settle, the editor previews only a floor outline.
        // Frame that footprint with the same camera rule as a finished house.
        const points = b.walls?.length ? b.walls.flatMap(w => [w.from, w.to])
          : [...(b.levels || []).flatMap(l => l.outline || []), ...(b.rooms || []).flatMap(r => r.polygon || [])];
        return points.map(p => [c * p[0] - s * p[1] + (b.position?.[0] || 0), s * p[0] + c * p[1] + (b.position?.[1] || 0)]);
      });
      if (points.length) {
        const xs = points.map(p => p[0]), ys = points.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
        bounds = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, span: Math.max(x1 - x0 + 7, y1 - y0, 20) };
      }
      const reach = Math.max(bounds.span * FT, 20);
      Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 0.5, far: reach * 6 }); sun.shadow.camera.updateProjectionMatrix();
      // The filter is counted in texels: hold the soft edge near 5 cm on any lot.
      sun.shadow.radius = Math.min(4, Math.max(1, .05 / (2 * reach / sun.shadow.mapSize.x)));
      // Geometry invalidation is independent of the once-a-minute clock move.
      sun.shadow.needsUpdate = true; indoorSky = null;
      if (!editor) {
        twin.groups.roof.visible = twin.groups.gableFull.visible = true;
        twin.groups.gableCut.visible = false;
        viewing = createViewing(view, twin, b => buildingGround(plan, b), key => {
          state.view = key; sun.shadow.needsUpdate = true; applyLights();
          el.dispatchEvent(new CustomEvent('twinviewchange', { detail: key }));
        }, {explicit: true});
      }
      if (!editor) {
        view.levels?.stop();
        view.levels = createLevels(view, {host: el, visibility: key => {
          viewing.select(key); bakedViewer?.viewChanged(); applyLights();
        }});
        if (savedView) {
          const nav = savedView.navigation.state;
          const building = plan.buildings.find(b => b.id === nav.building);
          const valid = (!nav.building || building)
            && (!nav.floor || building?.levels.some(l => l.id === nav.floor))
            && (!nav.room || (building?.rooms || plan.site?.yard_rooms || []).some(r => r.id === nav.room));
          if (!valid || view.restoreView(savedView, {keepCard: true}) === false)
            view.levels.go({level: 'house'}, {immediate: true, idle: true});
        } else view.levels.go({level: 'house'}, {immediate: true});
      } else {
        view.setView(twin.groups.levels[state.view] ? state.view : 'ext');
        if (view.orthoName()) view.setOrtho(view.orthoName());
        else if (!(preserveCamera && (framed || cameraMoved))) view.setCamera(state.camera);
      }
      updateTime();
      if (points.length) framed = true;
      if (levelsToRestore) view.showLevels(levelsToRestore, { faint: faintToRestore });
      attachSheet();
      invalidateSelectionBounds();
      applyActiveMode(twin.root);
      warmViewMode(state.viewMode);
      paintSelection();
      if (lampWarmups) await lampWarmups.resume(true, warmViewing);
      else await viewing?.warm();
      releaseViewing?.();
      if (disposed || version !== revision || plan !== nextPlan) return {adopted: false};
      firstPictureReady = true;
      view.ready = true;
      pieceVisibility?.apply(scene);
      reflections.request();
      if (yardLater && !reuseYard) deferYard(nextPlan, version, timing);
      startBake();
      el.dispatchEvent(new CustomEvent('twinrebuilt', { detail: view }));
      return {adopted: !disposed && version === revision && plan === nextPlan};
      } finally {
        try { if (lampWarmups) await lampWarmups.resume(changedScene); }
        finally { releaseViewing?.(); }
        if (version === revision) {
          view.ready = !disposed && !!twin;
          if (view.ready && bakeWaiting && !plantsPending && !view.yardSettling) startBake();
        }
      }
      })();
      rebuildWork = work;
      return work.finally(() => { if (rebuildWork === work) rebuildWork = null; });
    },
    dispose() {
      lateOpeningAbort?.abort();
      clearTimeout(lateOpeningTimer); lateOpenings.clear();
      recovery.dispose();
      renderer3.domElement.removeEventListener('webglcontextlost', contextLost);
      renderer3.domElement.removeEventListener('webglcontextrestored', contextRestored);
      void view.panelTest?.stop();
      panelBlocks?.restore();
      bakedViewer?.dispose();
      environmentLight?.dispose(); ++environmentEpoch;
      runDrag?.live.dispose();runDrag=null;
      pieceVisibility?.restore();
      reflections.dispose();
      if (disposed) return;
      disposed = true; ++revision; view.ready = false;
      lookRead?.abort();
      shaderLook.abort(); programQueue?.stop(); frameWaits.clear();
      el.removeEventListener('twinyardrebuilt', redrawAfterYard);
      view.meter?.stop();
      view.gridDebug?.stop();
      view.materialWatcher?.stop();
      clearTimeout(plantDeadline);
      view.plantWatcher?.stop();
      view.plantMixWatcher?.stop();
      view.planWatcher?.stop();
      view.neighbourhoodControl?.stop();
      void neighbourhoodSwitch?.stop(); view.neighbourhoodDrawer?.stop();
      for (const release of [...materialBindings.values()]) release();
      view.levels?.stop();
      clearInterval(timeTimer); clearTimeout(previewIdle);
      weatherPoll?.stop(); weatherPreview.stop(); plantWind.dispose();
      seasonPreview.stop(); seasons.dispose();
      for (const name of ['pointerdown', 'pointermove', 'keydown', 'input']) document.removeEventListener(name, previewActivity);
      view.live?.stop();
      lightingHandover?.stop();
      view.bake?.stop();
      view.idle?.stop(); view.glance?.stop(); view.glanceSettings?.stop();
      view.energySettings?.stop(); view.stageSettings?.stop(); view.weatherSettings?.stop(); view.timeScrub?.stop(); view.nightBrightnessControl?.stop();
      view.sound?.stop();
      document.removeEventListener('chf-house-layout-changed', soundLayoutChanged);
      if (probeRun) {
        probeRun.reject(new Error('The twin was disposed during the probe.')); probeRun = null;
      }
      renderer3.setAnimationLoop(null); view.looping = false; view.frameSteps.clear(); frameTiming.clear(); observer.disconnect(); controls.dispose();
      view.editorCamera?.dispose();
      clearSheet(); sheetSpec = null;
      restoreSelection();
      focusStyle.dispose();
      selectionWarm.geometry.dispose(); selectionWarm.material.dispose();
      selectionBoxWarm.geometry.dispose(); selectionBoxWarm.material.dispose();
      restoreFloors();
      viewing?.dispose(); viewing = null;
      for (const release of retiredViewing) release();
      retiredViewing.clear();
      if (twin) { scene.remove(twin.root); release(twin); }
      installHeldModels();
      unlit.dispose();
      modeMaterials.dispose();
      warmedModeKeys.clear();
      seasonTouches.dispose(); eaves.dispose(); precipitation.dispose(); weatherSurface.dispose(); cloudShadow.dispose(); stageHaze.dispose(); sky.dispose(); sun.shadow.dispose();
      post?.dispose();
      clouds.dispose();
      renderer3.dispose(); renderer3.forceContextLoss(); renderer3.domElement.remove();
      if (window.__twin === view) delete window.__twin;
    },
  };
  function deferYard(nextPlan, version, timing = null) {
    yardPlan = nextPlan;
    // A task boundary lets the accepted house paint before synchronous yard
    // builders run. The complete old yard stays attached until adoption.
    view.yardSettling = true; view.yardError = null;
    const task = ++yardTask;
    const current = () => !disposed && version === revision && task === yardTask;
    const debt = pendingYardExposure, cover = twin.skyCover;
    const expose = async root => {
      const complete = await writeWeatherOpenSliced(root, cover, 1, null, {
      isCurrent: current,
      isPaused: () => !!view.isGestureActive?.(),
      });
      if (complete && pendingYardExposure === debt) pendingYardExposure = null;
      return complete;
    };
    const run = async () => {
      let deferred = false;
      try {
      if (!current()) return;
      // A later gesture may start before this task gets its turn. Keep heavy
      // yard/neutral-cover work out of that pointer lane too.
      if (view.isGestureActive?.()) { deferred = true; setTimeout(run, 50); return; }
      const looks = twin?.looks;
      if (yardGroup?.userData.yardKey === yardKey(nextPlan, kit, tier, { viewing: !editor, stage:stageForPlan(nextPlan), looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse })) {
        if (!await expose(yardGroup)) return;
        sun.shadow.needsUpdate = true; reflections.request(); render();
        return;
      }
      const previous = yardGroup, materials = new Map(previous?.userData.materials);
      const retained = () => expandKeepMaterials([...(twin?.materials.values() || []), ...(yardGroup?.userData.materials?.values() || [])]);
      let group;
      yardBuilding = { task, version, plan: nextPlan, key: yardKey(nextPlan, kit, tier, { viewing: !editor, stage:stageForPlan(nextPlan), looks, bakedPlantCards: bakedHouse, livePlantCards, bakedHouse }) };
      try {
        const stop = editSpan(timing?.detail, 'yard');
        try { ({ group } = await buildYard(nextPlan, kit, tier, { viewing: !editor, looks, stage:stageForPlan(nextPlan), bakedPlantCards: bakedHouse, livePlantCards, bakedHouse, materials, timing: timing?.detail, previous, skyCover: twin?.skyCover, renderer: renderer3, compileAsync: compileFor, drawPlantCards, canPrebake: () => !disposed && view.ready && !compiling, onFireplaceModelLoaded: (id,data) => {if(twin){twin.fireplaceModelFrames.set(id,data);twin.refreshFireplaceEffects?.(nextPlan);}}, notify: () => { if (!disposed) render(); } })); }
        finally { stop(); }
        // Even a completely reused yard resolves in microtasks. Its live and
        // neutral exposure/adoption must have their own task after building.
        await new Promise(resolve => setTimeout(resolve, 0));
        if (!current() || view.isGestureActive?.()) {
          const keep = retained(), released = group.userData.releasePlants?.(keep);
          disposeObject(group, { keepMaterials: keep, skipMaterials: released });
          if (current()) { deferred = true; setTimeout(run, 50); }
          return;
        }
        // Restore the current bake's materials before viewing clones them or
        // the yard releases them. Keep lighting on the old yard while building.
        const lampWarmups = lightingHandover?.replaceScene();
        let releaseViewing, changedScene = false;
        try {
          if (!editor && view.bake) {
            view.bake.stop({replacing:true});
            bakeWaiting = true;
          }
          lampWarmups?.holdPicture();
          firstHiddenLook = null;
          const selected = viewing?.snapshot().pinned;
          releaseViewing = retireViewing();
          changedScene = true;
          // Reused yard parts still carry the old Focus presentation. Restore
          // before adoption/disposal, then style the accepted group below.
          restoreSelection();
          group.userData.adoptParts?.({exposure: false});
          group.userData.showNeighbourhood?.(neighbourhoodReady);
          twin.groups.site.add(group); twin.yardGroup = group; yardGroup = group;
          bakedViewer?.modelsChanged();
          applyYardLook(yardGroup, plan); applyWaterLook(yardGroup, plan);
          syncStage(plan);
          freezeViewerMatrices(twin, {editor});
          if (previous) {
            const keep = retained(); previous.removeFromParent();
            const released = previous.userData.releasePlants?.(keep);
            disposeObject(previous, { keepMaterials: keep, skipMaterials: released });
          }
          // Finish adopting the viewing materials before sliced exposure yields
          // to a newer yard task that may keep this group.
          if (!editor) {
            viewing = createViewing(view, twin, b => buildingGround(plan, b), key => {
              state.view = key; sun.shadow.needsUpdate = true; applyLights();
              el.dispatchEvent(new CustomEvent('twinviewchange', { detail: key }));
            }, { explicit: true });
            viewing.select(selected || 'ext');
          }
          if (lampWarmups) await lampWarmups.resume(true, warmViewing);
        } finally {
          try { if (lampWarmups) await lampWarmups.resume(changedScene); }
          finally { releaseViewing?.(); }
        }
        if (!current()) return;
        if (!await expose(group)) return;
        if (timing) {
          timing.yard_reused_parts = group.userData.yardReusedParts || [];
          timing.yard_rebuilt_parts = group.userData.yardRebuiltParts || [];
        }
        const grassOnly = !!previous && group.userData.yardRebuiltParts?.length === 1 && group.userData.yardRebuiltParts[0] === 'grass'
          && previous.userData.yardEdgeKey === group.userData.yardEdgeKey;
        if (!grassOnly) reflections.rebuild(plan, twin.root);
        else reflections.invalidateExclusions?.();
        pieceVisibility?.apply(scene);
        invalidateSelectionBounds();
        if (!grassOnly) { sun.shadow.needsUpdate = true; reflections.request(); }
        if (selectionStyle) paintSelection(); else if (!view.looping || renderingPaused) render();
        el.dispatchEvent(new CustomEvent('twinyardrebuilt', { detail: view }));
      // A failed yard still owes exposure; readiness waits until a later retry succeeds.
      } catch (error) { if (current()) view.yardError = error; el.dispatchEvent(new CustomEvent('twinerror', { detail: error })); }
      } finally {
        if (!deferred && current()) {
          view.yardSettling = false;
          if (bakeWaiting) startBake();
        }
      }
    };
    setTimeout(run, 0);
  }
  function addIncompletePieces(next, nextPlan) {
    const extras = new Map();
    // The generator's structural floors cover room polygons; unattached
    // ghost openings cannot go through its wall-hole builder. Keep those
    // saved pieces visible and identifiable while the house is incomplete.
    for (const building of nextPlan.buildings || []) {
      for (const [kind, pieces] of [['room', building.rooms || []], ['opening', building.openings || []]]) {
        for (const piece of pieces) {
          const key = `${building.id}:${piece.id}`;
          if (next.pieces.has(key)) continue;
          const level = building.levels.find(l => l.id === piece.level);
          const group = next.groups.levels[`${building.id}:${piece.level}`]?.children.find(g => g.userData.buildingId === building.id);
          if (!level || !group || (kind === 'opening' && !piece.position)) continue;
          if (!extras.has(group)) { const extra = new THREE.Group(); group.add(extra); extras.set(group, extra); }
          const renderGroup = extras.get(group);
          const ghost = piece.state === 'ghost', data = { pieceId: piece.id, buildingId: building.id, kind, ghost };
          const buildingMaterials = next.buildings.get(building.id).model.materials;
          const material = buildingMaterials.get(ghost ? 'ghost#38bdf8' : 'floor');
          const objects = [];
          const add = geometry => {
            const mesh = new THREE.Mesh(geometry, material);
            Object.assign(mesh.userData, data, { pieceObjects: objects }); if (ghost) markEditorOverlay(mesh); renderGroup.add(mesh); objects.push(mesh);
            if (ghost) {
              const edge = new THREE.LineSegments(new THREE.EdgesGeometry(geometry), buildingMaterials.get('ghostEdges'));
              edge.computeLineDistances(); Object.assign(edge.userData, data); renderGroup.add(markEditorOverlay(edge)); objects.push(edge);
            }
          };
          if (kind === 'room') {
            const holes = stairHoles(building, level);
            add(stairFloorGeometry(piece.polygon, roomFloor(level, piece) + .012, roomFloor(level, piece) + .012, holes));
          } else {
            const [x, y] = piece.position, height = piece.head - piece.sill;
            const wall = building.walls.find(w => w.id === piece.wall);
            const angle = wall ? Math.atan2(wall.to[1] - wall.from[1], wall.to[0] - wall.from[0]) : 0;
            add(new THREE.BoxGeometry(piece.width, height, .08).rotateY(angle)
              .translate(x, level.elevation + (wall ? openingFloor(building, wall, piece.at).offset : 0) + piece.sill + height / 2, -y));
          }
          next.pieces.set(key, objects);
          const geometry = objects[0].geometry; geometry.computeBoundingBox();
          next.pieceBounds.set(key, { box: geometry.boundingBox.clone(), group, data });
          const proxy = new THREE.Mesh(geometry.clone(), buildingMaterials.get('pick'));
          Object.assign(proxy.userData, data); proxy.layers.set(PICK_LAYER); group.add(proxy); next.pickObjects.set(key, proxy);
        }
      }
    }
    for (const group of extras.values()) mergeStatic(group);
  }
  function release(model, keepMaterials = new Set(), keepGeometries = new Set()) {
    const keep = expandKeepMaterials(keepMaterials);
    const disposed = new Set();
    model.root.traverse(o => {
      const released = o.userData.releasePlants?.(keep);
      if (released) for (const m of released) disposed.add(m);
    });
    disposeObject(model.root, { keepMaterials: keep, keepGeometries, skipMaterials: disposed });
    // Materials with no geometry (e.g. an empty polygon) still own requests.
    model.materials.forEach(m => { if (!keep.has(m) && !disposed.has(m)) { disposed.add(m); m.dispose(); } });
  }
  // What the live meshes beside the baked ones are lit with.
  function applyLookLights() {
    if (!tierLook || state.unlit) return;
    timeLook = shadowedLook && bakedViewer?.displayed && !bakedViewer.needsLowLight ? (bakedViewer.shownLook || shadowedLook) : tierLook;
    scene.environmentIntensity = timeLook.environment;
    sun.intensity = timeLook.sunClear; moon.intensity = timeLook.moon;
    sun.color.setRGB(...timeLook.sunColor, THREE.SRGBColorSpace);
    moon.color.setRGB(...timeLook.moonColor, THREE.SRGBColorSpace);
    ambient.intensity = timeLook.ambient;
    ambient.color.setRGB(...timeLook.skyFill); ambient.groundColor.setRGB(...timeLook.groundFill);
    renderer3.toneMappingExposure = timeLook.exposure;
    for (const [light, dir] of [[sun,bakedViewer?.shownSky?.sunDirection], [moon,bakedViewer?.shownSky?.moonDirection]]) {
      if (dir) light.position.copy(light.target.position).addScaledVector(new THREE.Vector3(...dir), Math.max(bounds.span * FT * 2, 40));
    }
  }
  function canMeasureEnvironment() {
    return wantsBaked && !disposed && !drawingHeld && !state.unlit && !awaitingCrashRestore && !renderer3.getContext().isContextLost?.();
  }
  function measureBakedEnvironment() {
    if (!canMeasureEnvironment() || !environmentCpu || !bakedSky || sky.pending) return;
    const epoch = ++environmentEpoch, cpu = environmentCpu;
    const direction = bakedSky.sunDirection;
    ++environmentMeasurements;
    // The side is diagnostic only. Baked still derives its side from top/bottom.
    void environmentLight.measure(sky.environment, [-direction[0],0,-direction[2]]).then(measured => {
      if (!measured || epoch !== environmentEpoch || !canMeasureEnvironment()) return;
      const next = environmentCorrection(cpu, measured, skyCorrection, bakedSky.overcast === 0 && bakedSky.fog === 0 && view.weather.rate === 0);
      if (!correctionChanged(cpu, skyCorrection, next)) return;
      skyCorrection = next;
      lightAnchor = {cpu:bakedCpu, correction:next};
      bakedSky = {...bakedSky, skyIrradiance:applyEnvironmentCorrection(bakedCpu, skyCorrection)};
      bakedViewer?.light(bakedSky);
    }).catch(() => {}); // Optional fill readback must never reject into the frame loop.
  }
  function applyTimeLook(moved = false, forceSky = false, cheap = false) {
    if(moved)neighbourhood?.resetBirds();
    if (drawingHeld) return;
    view.weather=currentWeather();lastWeather=weatherLightingKey(view.weather);
    const seasonNow=clockNow(),seasonSite=resolveSite(site,seasonNow);
    view.season=seasonState(seasonNow,seasonSite.lat,groundWeather,{neutral:editor&&!state.liveWeather,preview:seasonPreview.get()});
    seasons.update(view.season);
    stageHaze.set({enabled:!state.unlit,extinction:weatherExtinction(view.weather),sunAirVisibility:sunAirVisibility(view.weather)});
    cloudShadow.set({enabled:!state.unlit});
    sky.setEnabled(!state.unlit);
    if (state.unlit) {
      timeLook = lookAt(45);
      scene.background = new THREE.Color('#171e27');
      scene.environment = null; scene.environmentIntensity = 0;
      sun.intensity = moon.intensity = ambient.intensity = 0;
      renderer3.toneMappingExposure = 1;
      return;
    }
    const now = clockNow(), located = resolveSite(site, now), date = previewDate(now, state.time === 'scrub' ? state.previewHour : state.time, located);
    const solar = sunPosition(date, located.lat, located.lon), lunar = moonPosition(date, located.lat, located.lon);
    const illumination = moonIllumination(date), overcast = view.weather.clouds.coverage;
    const sunDir = modelDirection(solar.azimuth, solar.altitude, located.front_bearing_deg);
    const moonDir = modelDirection(lunar.azimuth, lunar.altitude, located.front_bearing_deg);
    const cloudWeather=view.weather.clouds,extinction=weatherExtinction(view.weather),fog=weatherHaze(view.weather),radianceInput={sunDir,moonDir,moonFraction:illumination.fraction,overcast,fog};
    stageHaze.set({fogColour:fogColour(radianceInput)});
    const cloudIrradiance=sampleSkyIrradiance(radianceInput);
    clouds.update(cloudWeather,{sunDir,moonDir,frontBearingDeg:located.front_bearing_deg,
      sunRadiance:transmittance([sunDir[0],Math.max(0,sunDir[1]),sunDir[2]]).map(v=>v*10),
      moonRadiance:transmittance(moonDir).map(v=>v*.02*illumination.fraction),
      ambientTop:cloudIrradiance.top,ambientBottom:cloudIrradiance.bottom,extinction,fogColour:fogColour(radianceInput)});
    cloudShadow.set({sunDir,moonDir});
    cloudShadow.frame(performance.now()/1000);
    const skyChanged = sky.update({sunDir, moonDir, moonPhase:illumination.phase, moonFraction:illumination.fraction,
      moonDistanceKm:lunar.distance, siderealTime:localSiderealTime(date,located.lon),
      frontBearingDeg:located.front_bearing_deg, overcast, fog, extinction, latitude:located.lat, force:moved || forceSky});
    // A step that leaves the sky as it was keeps a running measurement of it.
    if (skyChanged) { ++environmentEpoch; stageHaze.refresh(); }
    const lookFor = shadows => lookAt(solar.altitude * 180 / Math.PI, { altitude: lunar.altitude, fraction: illumination.fraction },
      { shadows, overcast, sunTransmittance:cloudShadow.centre(), zenith:cloudIrradiance.top, ground:sky.horizon([0,-1,0]).toArray(), nightBrightness });
    tierLook = lookFor(settings.shadows);
    // Baked light has its own shadows, so its day is High's, not Low's brighter fill.
    shadowedLook = wantsBaked ? lookFor(true) : null;
    scene.background = sky.clearCube; scene.backgroundIntensity = 1;
    scene.environment = environment;
    if (wantsBaked) {
      // A factor measured under one weather is wrong under the next (thick cloud's 11 on fog
      // would flash), so a weather change keeps the light itself until the sky is measured again.
      if (bakedCpu && bakedWeather !== lastWeather) {
        skyCorrection = carryEnvironmentCorrection(bakedCpu, cloudIrradiance, skyCorrection, overcast, fog, true,
          bakedSky?.overcast === 0 && bakedSky?.fog === 0);
        lightAnchor = {cpu:cloudIrradiance, correction:skyCorrection};
      } else if (lightAnchor) {
        skyCorrection = carryEnvironmentCorrection(lightAnchor.cpu, cloudIrradiance, lightAnchor.correction, overcast, fog);
      }
      bakedWeather = lastWeather;
      bakedCpu = cloudIrradiance;
      if (skyChanged || !environmentCpu) environmentCpu = cloudIrradiance;
      bakedSky = {look: shadowedLook, sunDirection: sunDir, cloudTransmittance: cloudShadow.centre(),
        skyIrradiance: applyEnvironmentCorrection(cloudIrradiance, skyCorrection), overcast, fog, moonDirection: moonDir, moonFraction: illumination.fraction};
      bakedViewer?.light(bakedSky);
      if (skyChanged && !sky.pending) measureBakedEnvironment();
    }
    applyLookLights();
    for (const [name, dir] of Object.entries(ORTHO_HORIZON_DIRS)) {
      toneMapOrthoSky(sky.horizon(dir), orthoBackgrounds[name]);
    }
    for (const [light, position] of [[sun, solar], [moon, lunar]]) {
      const heldDirection = bakedViewer?.shownSky?.[light === sun ? 'sunDirection' : 'moonDirection'];
      const [x, y, z] = heldDirection || modelDirection(position.azimuth, position.altitude, located.front_bearing_deg);
      const radius = Math.max(bounds.span * FT * 2, 40);
      light.target.position.set(bounds.x * FT, 0, -bounds.y * FT);
      light.position.set(bounds.x * FT + x * radius, y * radius, -bounds.y * FT + z * radius);
    }
    // Rendering and lamp changes do not refresh the sun map. The clock moves
    // it at most once per minute, including rapid test-clock changes. A person
    // choosing another time of day sees its shadows at once.
    if (!cheap && (moved || performance.now() - lastShadowUpdate >= 60000)) {
      sun.shadow.needsUpdate = true; lastShadowUpdate = performance.now();
    }
    if (!cheap && (skyChanged || moved)) reflections.request();
  }
  function updateTime(moved = false, forceSky = false) {
    if (disposed) return;
    const before = programQueue && programLook();
    applyTimeLook(moved, forceSky); applyLights();
    // The clock runs every minute. Shaders already queued stay valid unless
    // the look changes what their programs are keyed on.
    if (!programQueue || before !== programLook()) {
      if (programQueue) {
        shaderLookChanged();
        view.bakedLighting?.timeChanged();
      }
      view.onTimeLook?.();
      if (!lightingHandover?.replacing() && (!view.bakedLighting || !view.onTimeLook)) viewing?.warm();
    }
    render();
    el.dispatchEvent(new CustomEvent('twintimechange', { detail: state.time }));
  }
  function initialHiddenReady(look = programLook()) {
    return firstHiddenLook?.viewing === viewing && firstHiddenLook?.look === look;
  }
  function resetPreviewIdle() {
    clearTimeout(previewIdle);
    if (!editor && state.time !== 'now') previewIdle = setTimeout(expireTimePreview, 120000);
  }
  function expireTimePreview() { if (!editor && state.time !== 'now') view.setTime('now'); }
  function previewActivity() {
    if (state.time !== 'now') resetPreviewIdle();
  }
  function lightingStatus() {
    if (bakedViewer) return bakedViewer.status();
    if (wantsBaked) return bakedStartFailure ? {state:'low', step:'unsupported'} : {state:'loading', step:'layout'};
    let status;
    if (state.unlit) status = {state:'off (Unlit)'};
    else if (!bakes) status = {state:'off'};
    else if (plantsPending) status = {state:'waiting for plants'};
    else if (bakeWaiting && view.yardSettling) status = {state:'waiting for the yard'};
    else status = view.bake?.status?.() || {state:'loading', step:'layout'};
    return {...status, starts:bakeStarts};
  }
  let bakedImport, bakedSky, bakedStartFailure;
  async function loadBakedViewer(key) {
    if (disposed || !twin || !wantsBaked || recovery.blocked) return;
    if (plantsPending || view.yardSettling) { bakeWaiting = true; return; }
    const root = twin.root;
    try {
      bakedImport ??= import('./baked/viewer.js');
      const {createBakedViewer} = await bakedImport;
      if (disposed || root !== twin?.root || !wantsBaked || recovery.blocked) return;
      bakedViewer ??= createBakedViewer({
        renderer: renderer3, scene, camera: () => camera, sky: () => sky.cube ?? scene.background,
        uncut: options => viewing?.uncut(options), pieceVisibility,
        withPieces(run) {
          pieceVisibility.restore({keepHiddenPads: true});
          try { return run(); } finally { pieceVisibility.apply(scene); }
        },
        api: (path, init) => {
          const url = base() + path;
          return fetch(window.chfAuthUrl?.(url) ?? url, init);
        },
        base: base(),
        status: bakedStatus || (() => {}), wake: () => { if (!view.looping) render(); },
        restoreContext: () => updateTime(false, true),
        onPresentation: syncLowLighting,
        onLowFallback: syncLowLighting,
        onLightPresentation: syncLowLighting,
        showBaked: () => !state.unlit,
        canRebind: () => !plantsPending && !view.yardSettling,
      });
      if (bakedSky) bakedViewer.light(bakedSky);
      applyLights();
      await bakedViewer.rebuild({root, plan, site, key,
        kit: {materials: view.kitMaterials, manifest: view.materialManifest}});
    } catch (error) {
      bakedImport = null;
      if (!disposed && root === twin?.root && wantsBaked && !recovery.blocked) {
        bakedStartFailure = true;
        console.warn('Baked lighting could not start:', error);
        bakedStatus?.('Baked lighting could not start, so this screen shows Low.');
      }
    }
  }
  function startBake() {
    if (plantsPending || !editor && view.yardSettling) { bakeWaiting = true; return; }
    bakeWaiting = false;
    if (wantsBaked) void loadBakedViewer();
    const replacing = bakes && (editor || !state.unlit);
    view.bake?.stop({replacing});
    if (!replacing) { view.bakedLighting?.fallback(); return; }
    view.bakePlan = plan;
    bakeSignature = editor ? editorBakeText(plan) : planText(plan);
    if (editor) {
      // Re-read the final plan after in-place deforms. Never clone the edited
      // scene: it contains sheets, handles and temporarily ghosted finishes.
      // The viewer's full-wall topology preserves its existing atlas keys.
      const bakePlan = plan;
      let physical = null, physicalYard = null, modelYardJob = null, physicalReady = false, modelYardWarned = false;
      const ensurePhysical = () => {
        if (!physical) {
          // Medium model loading yields exactly full + lod1 (or full alone),
          // independent of receiver quality; never lod2 or a heavy stand-in.
          physical = buildTwin(bakePlan, kit, tier, { viewing: true, bakeSource: true, modelTier: 'medium' });
          const build = physical;
          build.ready = build.ready.then(() => { if (physical === build) physicalReady = true; });
        }
        return physical;
      };
      const yardMaterials = new Set();
      const copyReceivers = node => {
        const original = bakeAuthoredMaterial(yardGroup, node) || selectedMaterials.get(node) || faded.get(node) || modeMaterials.sourceOf(node) || unlit.sourceOf(node) || node.material;
        const shown = node.material;
        node.material = original;
        const receives = atlasMesh(node);
        node.material = shown;
        const children = node.children.map(copyReceivers).filter(Boolean);
        if (!receives && !children.length) return null;
        // Skip trees, grass instances, props and editor layers entirely. Only
        // receiving buffers are copied; authored materials remain shared.
        const copy = receives ? node.clone(false) : new THREE.Group();
        copy.name = node.name; copy.userData = { ...node.userData };
        copy.position.copy(node.position); copy.quaternion.copy(node.quaternion); copy.scale.copy(node.scale);
        if (receives) { copy.geometry = node.geometry.clone(); copy.material = original; yardMaterials.add(original); }
        if (children.length) copy.add(...children);
        return copy;
      };
      registerBakeSource(twin.root, () => buildTwin(withoutSurfaceMaterials(bakePlan), { ...kit, manifest: {} }, BAKE_SOURCE_TIER,
        { viewing: true, bakeSource: true, sourceModels: tier === 'high' || tier === 'max', weatherSampleSource: twin.root }).root, { extras: false,
          // Authored viewer-shaped materials classify alpha and supply physical
          // reach inputs. Drawn editor fades, focus and selection never enter.
          alphaRoots: () => {
            ensurePhysical();
            physical.root.updateMatrixWorld(true);
            return [physical.root, ...(yardGroup ? [yardGroup] : [])];
          },
          receiverRoots: () => {
            ensurePhysical();
            if (!physicalYard && yardGroup) {
              physicalYard = copyReceivers(yardGroup) || new THREE.Group();
              physicalYard.matrixAutoUpdate = false; physicalYard.matrix.copy(yardGroup.matrixWorld);
            }
            return [physical.root, ...(physicalYard ? [physicalYard] : [])];
          },
          modelRoot: () => physicalReady ? physical.root : null,
          modelReady: async () => {
            const build = ensurePhysical();
            await build.ready;
            if (physical !== build) return;
            if (yardGroup) {
              // The drawn editor yard has full-detail imports. Build only its
              // placed models as a viewer so their mid LODs are available too.
              modelYardJob ||= buildYard(bakePlan, kit, tier, { viewing: true, modelSource: true, modelTier: 'medium', stage: view.bakeStage, skyCover: build.skyCover }).then(yard => {
                if (physical !== build) { disposeObject(yard.group); return; }
                const modelYard = yard.group;
                applyYardLook(modelYard, bakePlan); applyWaterLook(modelYard, bakePlan);
                build.root.updateMatrixWorld(true); yardGroup.updateWorldMatrix(true, true);
                modelYard.matrixAutoUpdate = false;
                modelYard.matrix.copy(build.root.matrixWorld).invert().multiply(yardGroup.matrixWorld);
                build.root.add(modelYard);
              }).catch(error => {
                if (physical !== build) return;
                modelYardJob = null;
                if (!modelYardWarned) {
                  modelYardWarned = true;
                  console.warn('Bake yard models unavailable; continuing without their shadows.', error);
                }
              });
              await modelYardJob;
            }
          },
          dispose: () => {
            if (physical) release(physical);
            if (physicalYard) disposeObject(physicalYard, { keepMaterials: yardMaterials });
            physical = physicalYard = modelYardJob = null; physicalReady = false; yardMaterials.clear();
          } });
    }
    const host = document.getElementById('twin-controls');
    // Embeds may defer mounting the controller until they verify the exact key.
    // The editor and viewer retain their existing controller and mode defaults.
    (bake?.mount || mountBake)(view, twin.root, { ...(typeof bake === 'object' ? bake : {}),
      host: editor ? bake.host : host, mode: editor ? 'manual' : 'readonly', display: !editor,
      disabledReason: editor && state.unlit ? 'Switch from Unlit to bake lighting' : '', parent: host?.dataset.bakeParent === 'true' });
    if (lightingHandover) bakeStarts++;
  }
  function syncLowLighting() {
    view.bake?.setLightingVisible?.(!bakedViewer?.displayed || bakedViewer.needsLowLight);
    view.bake?.showStatus?.();
    applyLookLights();
    applyLights();
  }
  function roomLampIntensity(light) {
    light.userData.intensity ??= light.intensity;
    return state.unlit || liveLamps || !timeLook?.lamps ? 0 : light.userData.intensity;
  }
  function applyEveningLights() {
    if (!bakedViewer || !twin) return;
    const evening = [];
    for (const light of twin.roomLights) {
      const {level, levelId, room, buildingId, bakedLampId} = light.userData;
      const intensity = roomLampIntensity(light) * (viewing?.levelLampAlpha(level) ?? 1);
      if (intensity <= 0) continue;
      const rgb = light.color.getRGB(new THREE.Color(), THREE.SRGBColorSpace).toArray().map(channel => channel * 255);
      evening.push({ids: bakedLampId ? [bakedLampId] : [], rgb, room, level: levelId, building: buildingId,
        position: light.getWorldPosition(new THREE.Vector3()), candela: intensity * light.width * light.height});
    }
    bakedViewer.evening(evening);
  }
  function applyLights() {
    neighbourhood?.setNightGlow(state.unlit?0:(timeLook?.windowGlow??0)*view.emitterGain);
    if (!twin) return;
    const night = !!timeLook?.lamps;
    const useLow = !bakedViewer?.displayed || bakedViewer.needsLowLight;
    neighbourhood?.setBakedLight(!useLow);
    twin.roomLights.forEach(l => {
      // Each lamp keeps its own intensity, so leaving Lights mode (even after a
      // rebuild in it) lights it again; visibility follows the shown levels.
      const intensity = roomLampIntensity(l);
      const shownIntensity = intensity * (viewing?.levelAlpha(l.userData.level) ?? 1);
      const realtime = useLow ? shownIntensity : 0;
      l.userData.viewingIntensity = useLow ? intensity : 0;
      if (pieceVisibility) pieceVisibility.setLightIntensity(l, realtime);
      else l.intensity = realtime;
      // Live lamps zero the intensity but keep visibility, so the shader's light
      // count never changes and the first tap on Lights recompiles nothing.
      l.visible = !editor || !!twin.groups.levels[l.userData.level]?.visible;
    });
    applyEveningLights();
    twin.root.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) if (m.name === 'fixture' && !m.userData.fixtureModelGlow) m.emissiveIntensity = !liveLamps && night ? 2 : 0; });
  }
  if (new URLSearchParams(location.search).get('test') === '1') Object.assign(view, {
    grassInfo() {
      const {instances = 0, draws = 0, regions = 0, animated = false} = yardGroup?.userData.grass || {};
      return {tier, instances, draws, regions, animated};
    },
    reflectionInfo: () => reflections.info(),
    weatherPreviewDeadline: () => weatherPreview.deadline,
    seasonPreviewDeadline: () => seasonPreview.deadline,
    expireTimePreview,
    // A plain call stands in for the wall clock, so the sun shadow keeps its
    // once-a-minute redraw. A capture pinning the sun passes shadows:true: the
    // map otherwise stays drawn for the page's real time (after dark, the roofs).
    setClock(isoString, { shadows = false } = {}) {
      if (isoString !== null && !Number.isFinite(Date.parse(isoString))) throw new Error('Give an ISO clock time or null.');
      clock = isoString;
      if (shadows) lastShadowUpdate = -Infinity;
      updateTime(false, true);
    },
    cameraState() { return { position: camera.position.toArray(), target: controls.target.toArray() }; },
    // Retain the late-sky/test hook; the atmosphere now owns the fixed environment.
    applySky(texture) { texture?.dispose(); updateTime(false, true); },
    roofStats(buildingId) {
      let triangles = 0, maxError = 0;
      for (const [id, roof] of twin?.roofSurfaces || []) {
        if (buildingId && id !== buildingId) continue;
        const p = roof.positions;
        for (let i = 0; i < p.length; i += 9) {
          const x = (p[i] + p[i + 3] + p[i + 6]) / 3, y = (p[i + 1] + p[i + 4] + p[i + 7]) / 3, z = (p[i + 2] + p[i + 5] + p[i + 8]) / 3;
          maxError = Math.max(maxError, Math.abs(z - (heightAt(roof.sections, x, y) ?? z))); ++triangles;
        }
      }
      return { triangles, maxError };
    },
    pieceIds(buildingId) {
      return [...(twin?.pieceBounds.values() || [])].filter(record => record.data.buildingId === buildingId).map(record => record.data.pieceId);
    },
    pieceInfo(id, buildingId, pick = {}) {
      twin?.updateGhosts();
      const objects = twin?.pieces.get(pieceKey(id, buildingId, pick)), object = objects?.[0]; if (!object) return null;
      return { material: object.material.name, opacity: object.material.opacity, merged: objects.every(o => !!o.userData.merged), depthWrite: object.material.depthWrite,
        drawCalls: objects.filter(o => visible(o) && (o.isMesh || o.isLine)).reduce((sum, o) => sum + (Array.isArray(o.material) ? o.geometry.groups.length : 1), 0), polygonOffset: object.material.polygonOffset };
    },
    screenOf(id, buildingId, pick = {}) {
      const box = pieceBox(id, buildingId, pick); if (!box) return null;
      camera.updateMatrixWorld(true);
      const point = box.getCenter(new THREE.Vector3()).project(camera), rect = renderer3.domElement.getBoundingClientRect();
      return [rect.left + (point.x + 1) * rect.width / 2, rect.top + (1 - point.y) * rect.height / 2];
    },
    materialsWith(prop) {
      const materials = new Set();
      scene.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) if (prop in m) materials.add(m); });
      return [...materials].map(m => m.name || m.type);
    },
    sheetInfo() {
      if (!sheet) return null;
      const { ready, elevationFt, widthFt, depthFt } = sheet;
      return { ready, visible: !!sheet.object?.parent && visible(sheet.object), elevationFt, widthFt, depthFt };
    },
    levelKeys() { return Object.keys(twin?.groups.levels || {}); },
    levelVisibility() { return Object.fromEntries(Object.entries(twin?.groups.levels || {}).map(([key, group]) => [key, group.visible])); },
  });
  window.__twin = view;
  if (new URLSearchParams(location.search).get('test') === '1') {
    const [types, bake] = await Promise.all([
      import('./neighbourhood/types.js'), import('./neighbourhood/bake.js'),
    ]);
    view.kit = kit;
    view.neighbourhoodLab = { houseTypes: types.houseTypes, typePlan: types.typePlan,
      fitHouse: types.fitHouse, palette: types.palette, bakeType: bake.bakeType };
  }
  if (editor) view.editorCamera = mountEditorCamera(view, el);
  resize();
  try {
    if (viewer && !editor && recovery.panelStopped) {
      const {panelTestNotice} = await import('./panel_test.js');
      panelTestNotice(el, stoppedMessage);
    }
    if (viewer && !editor && !recovery.panelStopped && search.get('paneltest') === '1') {
      const {mountPanelTest} = await import('./panel_test.js');
      view.panelTest = mountPanelTest(el, view, async data => {
        const halt = new AbortController(), timer = setTimeout(() => halt.abort(), 8000);
        try {
          const response = await fetch(base() + 'api/house/panel-tests', {method:'POST',
            headers:{'Content-Type':'application/json'}, body:JSON.stringify(data), signal:halt.signal});
          if (!response.ok) throw Object.assign(new Error('Panel test save failed.'), {status:response.status});
        } finally { clearTimeout(timer); }
      }, panelBlocks);
    }
    view.plantWatcher = watchPlantSpecies(view, { stream: liveUpdates, required: requiredPlants });
    view.plantMixWatcher = watchPlantMixes(view, { stream: liveUpdates, required: requiredPlants });
    const firstMixes = usesLooks ? plantMixMap() : null;
    const firstLooks = usesLooks && !kit.bakeModels ? requestLooks(plan) : null;
    if (plantsPending) {
      // Draw after the short initial reads. Lighting can wait for the first
      // answers and, if they changed the yard, for its replacement to attach.
      const release = () => {
        if (disposed || !plantsPending) return;
        plantsPending = false;
        clearTimeout(plantDeadline);
        if (bakeWaiting) startBake();
      };
      plantDeadline = setTimeout(release, 30000);
      Promise.all([view.plantWatcher.first, view.plantMixWatcher.first]).then(release);
    }
    await Promise.all([view.plantWatcher.ready, view.plantMixWatcher.ready, firstLooks]);
    requiredPlants?.throwIfAborted();
    if (disposed) return view;
    if (usesLooks && kit.bakeModels) {
      await requestLooks(plan);
      if (lookReadIncomplete && !kit.bakeSignal.aborted) await requestLooks(plan, {retry: true});
      if (lookReadIncomplete && !kit.bakeSignal.aborted) throw new Error('Could not finish reading the merged models.');
    } else if (usesLooks && firstMixes !== plantMixMap() && plan.site?.beds?.some(bed => bed.plants?.mix)) lookPlan = null;
    requiredPlants?.throwIfAborted();
    await view.rebuild(plan);
    // Independent of the house root: full rebuilds and bake copies cannot
    // adopt, merge, or dispose this distant scenery.
    function neighbourhoodChanged(handle) {
      if(disposed || handle!==neighbourhood)return;
      handle?.setBakedLight(!!bakedViewer?.displayed && !bakedViewer.needsLowLight);
      handle?.setNightGlow(state.unlit?0:(timeLook?.windowGlow??0)*view.emitterGain);
      neighbourhoodReady=!!(handle?.group.parent||handle?.capturing);
      syncStage(plan);
      // Baked keeps its bound ground; other tiers replace only terrain on a ready/gone transition.
      yardGroup?.userData.showNeighbourhood?.(neighbourhoodReady);
      // The street announces itself more than once. A yard already being built for this same stage carries on.
      const wantedYard=twin&&yardKey(plan,kit,tier,{viewing:!editor,stage:stageForPlan(plan),looks:twin.looks,bakedPlantCards:bakedHouse,livePlantCards,bakedHouse});
      const underWay=view.yardSettling&&yardBuilding?.task===yardTask&&yardBuilding.version===revision&&yardBuilding.plan===plan&&yardBuilding.key===wantedYard;
      if(twin && !underWay && yardGroup?.userData.yardKey!==wantedYard){
        deferYard(plan,revision);
      }
      handle?.setWireframe(['wireframe','clay'].includes(state.viewMode));
      reflections.invalidateExclusions?.();
      el.dispatchEvent(new CustomEvent('twinneighbourhoodchange',{detail:handle?.data??null,bubbles:true}));
      if(handle)autoReadStyle(view,handle);
      if(!view.looping)render();
    }
    const materialCaches = new WeakMap();
    if (!houseOnly && !kit.bakeOnly) neighbourhoodSwitch = createNeighbourhoodSwitch({
      mount() {
        const neighbourMaterials=new Map();
        const neighbourRole=r=>{
          const key='role:'+r;
          if(!neighbourMaterials.has(key))neighbourMaterials.set(key,kitMaterial(r,kit,tier));
          return neighbourMaterials.get(key);
        };
        const neighbourColour=(id,role,materialId=id)=>{
          const ref=kit.materials?.[id]||Object.values(kit.materials||{}).find(r=>(r.id||r.asset)===id);
          const catalogue=manifest(kit),entry=catalogue[materialId]||catalogue[id]||catalogue[ref?.id||ref?.asset];
          return {colour:catalogue[id]?.color||catalogue[ref?.id||ref?.asset]?.color||ref?.color||null,
            meanColor:entry?.household?null:entry?.mean_color,authoredMap:entry?.source==='authored'};
        };
        neighbourhood = mountNeighbourhood(scene, {plan,kit,tier,stage:stageForPlan(plan),viewer:!editor,
          warmBirds:mesh=>view.compileModelMaterials(mesh),
          colourFor:neighbourColour,
          getWoodContext:()=>({latitude:site?.source==='default'?undefined:site?.lat,plants:(plan.site?.planting||[]).map(p=>{
            const species=plantSpeciesMap()[p.species];
            return species?{...p,base:species.base,kind:species.kind}:p;
          })}),
          materialFor(id,role) {
            const m=materialSlot({id},role,kit,tier,neighbourMaterials,neighbourRole);
            // Swept neighbourhood materials must also leave the provider cache so
            // switching back to a finish creates a fresh, live library instance.
            m.addEventListener('dispose',()=>{
              for(const [key,value] of neighbourMaterials)if(value===m)neighbourMaterials.delete(key);
            });
            return {material:m,...neighbourColour(id,role,m.userData.bakeMaterialId)};
          },
          edgeHeight:(x,y)=>groundAt(plan,x,y),
          getLawnMaterial:()=>[...(yardGroup?.userData.materials?.values()||[])].find(m=>m.name==='lawn'&&!m.userData.grassUniforms),
          isGestureActive:()=>!!view.isGestureActive?.(),
          isPaused:()=>renderingPaused||drawingHeld||document.hidden,
          stageFor(data) {return stageForPlan(plan,data,true);},
          onChange:neighbourhoodChanged});
        materialCaches.set(neighbourhood,neighbourMaterials);
        if(editor)view.neighbourhoodWatcher=watchTwinPlan(view,{neighbourhoodOnly:true});
        return neighbourhood;
      },
      dispose(handle) {
        view.neighbourhoodWatcher?.stop(); view.neighbourhoodWatcher=null;
        handle.dispose();
        // The provider may own source materials not retained by the final batch.
        // Release those too, rather than keeping their programs across switches.
        const cache=materialCaches.get(handle);
        for(const material of new Set(cache?.values()))material.dispose();
        cache?.clear(); materialCaches.delete(handle);
        neighbourhood=null; neighbourhoodReady=false;
      },
      afterChange(handle) {
        if(!handle)neighbourhoodChanged(null);
        else if(!neighbourhoodReady && handle.data)syncStage(plan);
      },
    });
    void neighbourhoodSwitch?.ready.catch(error=>console.error('Neighbourhood could not mount',error));
    if(editor && !houseOnly)view.neighbourhoodControl=mountNeighbourhoodControl(view,{editor:true});
    // Keep the outline program referenced for editor selection and the viewer
    // street-house card, so opening either never links a shader on the tap frame.
    if (compileFor && (editor || viewer && !['panel','kiosk','tabs'].some(key=>search.has(key)))) await view.compileModelMaterials(new THREE.Group().add(selectionWarm, selectionBoxWarm));
    // The viewer warms the whole scene through viewing.warm(). The neutral
    // editor has no viewing layer: warm its hidden weather objects explicitly,
    // against the same picture target, before Live weather can reveal them.
    if (editor && compileFor) await renderer3.compileAsync(precipitation.group,camera,scene);
    // Compile both hidden seasonal programs for the actual picture target in
    // viewers too: viewing.warm only expands the house's domain objects.
    if (compileFor) await renderer3.compileAsync(seasonTouches.group,camera,scene);
    view.ready = false;
    if (disposed) return view;
    view.materialWatcher = watchMaterialCatalogue(view, { stream: liveUpdates });
    // Live pushes draw through this loop instead of rendering a second time.
    view.looping = true;
    let lastFrame = performance.now();
    const lastBakedCamera = wantsBaked ? new THREE.Matrix4() : null;
    const lastBakedProjection = wantsBaked ? new THREE.Matrix4() : null;
    renderer3.setAnimationLoop(() => {
      const now = performance.now(), run = probeRun;
      timingState.busy = !!((compiling && now - holdSince < HOLD_MS) || rebuildWork || !view.ready || run || view.yardSettling || view.houseSettling || view.exposureSettling);
      timingState.visible = !document.hidden;
      for (const fn of frameTiming) fn(now, timingState);
      if (renderingPaused) { lastFrame = now; return; }
      if(!compiling || now-holdSince>=HOLD_MS) {
        clouds.frame(now/1000);
        const skyRefresh=sky.frame(now/1000);
        if(skyRefresh==='drift')reflections.requestSky();
        else if(skyRefresh) {
          reflections.request();
          if (skyRefresh === true && wantsBaked) measureBakedEnvironment();
        }
      }
      try {
      if (run) {
        const elapsed = now - run.start;
        const floorIndex = Math.min(run.floorIds.length - 1, Math.floor((elapsed - run.exterior) / run.floor));
        const stage = elapsed < run.exterior ? 'ext' : run.floorIds[floorIndex];
        if (stage !== run.stage) { view.setView(stage); view.setCamera('top'); run.stage = stage; }
        if (stage === 'ext') {
          const angle = run.angle + elapsed / run.exterior * Math.PI * 2;
          camera.position.set(controls.target.x + Math.cos(angle) * run.radius,
            controls.target.y + run.height, controls.target.z + Math.sin(angle) * run.radius);
        }
      }
      if (view.idle?.active()) view.idle.frame(now);
      else if (!view.cameraTransition) {
        view.editorCamera?.frame(now);
        controls.update();
      }
      const birdDt=(now-lastFrame)/1000;
      if(!drawingHeld&&!document.hidden&&birdDt<1)birdSeconds+=Math.min(.1,Math.max(0,birdDt));
      if (view.frameSteps.size) {
        const dt = Math.min(.1, Math.max(0, (now - lastFrame) / 1000));
        for (const step of [...view.frameSteps]) step(dt);
      }
      lastFrame = now;
      const drawn = view.meter || view.panelTest ? performance.now() : 0, beforeFrames = drawnFrames;
      view.panelTest?.beforeFrame(now);
      if (bakedViewer && !rebuildWork && view.ready) {
        camera.updateMatrixWorld();
        const still = !view.cameraTransition && lastBakedCamera.equals(camera.matrixWorld)
          && lastBakedProjection.equals(camera.projectionMatrix);
        lastBakedCamera.copy(camera.matrixWorld); lastBakedProjection.copy(camera.projectionMatrix);
        bakedViewer.step({still});
      }
      render();
      // Captures belong only to animation frames, never synchronous editor
      // render/rebuild/apply calls. One cube after 1.5 seconds of quiet.
      if (view.ready && !rebuildWork) reflections.frame();
      view.meter?.frame(now, performance.now() - drawn);
      view.panelTest?.afterFrame(now, performance.now() - drawn, drawnFrames > beforeFrames);
      ++fpsFrames;
      if (now - fpsSince >= 500) {
        fps = fpsFrames * 1000 / (now - fpsSince); fpsFrames = 0; fpsSince = now;
        lastStats.fps = fps;
      }
      if (run) {
        const delta = now - run.previous;
        if (delta > 0) { ++run.frames; run.samples.push(1000 / delta); }
        run.previous = now;
        run.drawCalls = Math.max(run.drawCalls, lastStats.drawCalls);
        run.triangles = Math.max(run.triangles, lastStats.triangles);
        const elapsed = now - run.start;
        if (elapsed >= run.exterior + run.floorIds.length * run.floor) {
          run.samples.sort((a, b) => a - b); probeRun = null;
          run.resolve({
            tier: reportedTier, fpsAvg: run.frames * 1000 / elapsed,
            fpsP5: run.samples[Math.max(0, Math.ceil(run.samples.length * 0.05) - 1)] || 0,
            drawCalls: run.drawCalls, triangles: run.triangles,
            gpu: view.renderer, ua: navigator.userAgent, at: new Date().toISOString(),
          });
        }
      }
      } catch (error) {
        if (view.panelTest && !view.panelTest.done) { void view.panelTest.fail(error); return; }
        if (!run) throw error;
        probeRun = null;
        run.reject(error); // runProbe's finally restores the camera, view and controls.
      }
    });
    if (new URLSearchParams(location.search).get('perf') === '1')
      view.meter = mountFrameMeter(el, { renderer3, gpu: view.renderer, tier, pixelRatio: settings.pixelRatio,
        stats: () => lastStats, lighting:lightingHandover ? lightingStatus : null });
    if (new URLSearchParams(location.search).get('grid') === '1')
      view.gridDebug = mountGridDebug(view, view.bake?.models);
    view.ready = true;
    if (liveUpdates) weatherPoll=mountWeatherState({onChange:ground=>{
      groundWeather=ground;
      if(typeof ground.source.configured_entity==='string')weatherEntity=ground.source.configured_entity || null;
      updateTime(false,true);
    }});
    // Uniform texture/geometry contents arrive without changing shader programs.
    sky.loadAssets(() => { if (!disposed) updateTime(false,true); });
    timeTimer = setInterval(() => updateTime(false, true), 60000);
    for (const name of ['pointerdown', 'pointermove', 'keydown', 'input']) document.addEventListener(name, previewActivity);
  } catch (error) { view.dispose(); throw error; }
  return view;
}

// The module also serves the hidden standalone preview. Embeds call mountTwin.
function mountTierMenu(tier, stored) {
  const toggle = document.getElementById('twin-tier');
  const menu = document.getElementById('twin-quality-menu');
  if (!toggle || !menu) return () => {};
  const search = new URLSearchParams(location.search);
  const active = viewerQuality(search, stored) ?? 'automatic';
  const label = value => value[0].toUpperCase() + value.slice(1);
  toggle.textContent = active === 'automatic' ? `Automatic · ${label(tier)}` : label(tier);
  toggle.disabled = false;
  toggle.setAttribute('aria-label', `Render quality, ${toggle.textContent}`);
  const events = new AbortController(), options = {signal: events.signal};
  const open = expanded => {
    menu.hidden = !expanded;
    toggle.setAttribute('aria-expanded', String(expanded));
    if (expanded) menu.querySelector('[aria-pressed="true"]')?.focus();
  };
  for (const value of tier === 'max' ? [...QUALITY_CHOICES, 'max'] : QUALITY_CHOICES) {
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = label(value);
    button.setAttribute('aria-pressed', String(active === value));
    button.addEventListener('click', () => {
      if (value === 'max') { open(false); toggle.focus(); return; }
      if (value === 'baked') clearBakedCrash();
      try { localStorage.setItem(QUALITY_STORAGE, value); }
      catch {
        const url = new URL(location.href);
        url.searchParams.delete('twincrash'); url.searchParams.delete('panelcrash');
        if (value === 'automatic') url.searchParams.delete('tier');
        else url.searchParams.set('tier', value);
        location.assign(url);
        return;
      }
      const url = new URL(location.href);
      url.searchParams.delete('twincrash'); url.searchParams.delete('panelcrash');
      url.searchParams.delete('tier');
      if (url.href === location.href) location.reload();
      else location.assign(url);
    }, options);
    menu.append(button);
  }
  toggle.addEventListener('click', () => open(menu.hidden), options);
  document.addEventListener('pointerdown', event => {
    if (!menu.hidden && !menu.contains(event.target) && !toggle.contains(event.target)) open(false);
  }, options);
  document.addEventListener('keydown', event => {
    if (menu.hidden || !menu.contains(document.activeElement) && document.activeElement !== toggle) return;
    if (event.key === 'Escape') { event.preventDefault(); open(false); toggle.focus(); }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const buttons = [...menu.querySelectorAll('button')];
      const at = buttons.indexOf(document.activeElement), delta = event.key === 'ArrowDown' ? 1 : -1;
      buttons[(at + delta + buttons.length) % buttons.length].focus();
    }
  }, options);
  return () => events.abort();
}

async function boot() {
  const host = document.getElementById('twin-canvas'); if (!host) return;
  const status = document.getElementById('twin-status');
  try {
    const response = await fetch(base() + withDraft('api/house/twin'));
    if (!response.ok) throw new Error('Could not load the house plan.');
    const snapshot = await response.json();
    if (!snapshot.plan) { status.textContent = 'No house plan has been saved yet.'; return; }
    const kitResponse = await fetch(base() + 'api/house/twin/kit/' + encodeURIComponent(snapshot.kit_id));
    if (!kitResponse.ok) throw new Error('Could not load the house style.');
    const kit = await kitResponse.json();
    let qualityStorage;
    try { qualityStorage = localStorage.getItem(QUALITY_STORAGE); } catch {}
    let bakedStatusWritten = false;
    const showBakedStatus = text => { bakedStatusWritten = true; status.textContent = text; status.hidden = !text; };
    const view = await mountTwin(host, { viewer: true, standalone:location.pathname.replace(/\/$/, '').endsWith('/house/twin'), qualityStorage, bakedStatus: showBakedStatus, plan: snapshot.plan, kit, round: snapshot.round ?? null, lighting: snapshot.lighting ?? null,
      bakedLightExpected: !snapshot.draft && !!snapshot.bake_key, site: snapshot.site, stage:snapshot.stage });
    if (view.graphicsRefused) return;
    if (!bakedStatusWritten) status.hidden = true;
    view.planWatcher = watchTwinPlan(view, { revision: snapshot.revision ?? { round: snapshot.round ?? null, kit_id: snapshot.kit_id } });
    const tierMenu = mountTierMenu(view.tier, qualityStorage);
    host.addEventListener('twintierchange', () => {
      const toggle = document.getElementById('twin-tier');
      if (toggle) { toggle.textContent = 'Low'; toggle.setAttribute('aria-label', 'Render quality, Low'); }
    });
    const sync = () => {
      document.querySelectorAll('[data-time]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.time === view.state.time)));
      document.querySelectorAll('[data-weather-preview]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.weatherPreview === view.state.weatherPreview)));
      document.querySelectorAll('[data-season-preview]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.seasonPreview === view.state.seasonPreview)));
    };
    host.addEventListener('twintimechange', sync);
    host.addEventListener('twinviewchange', sync);
    const click = event => {
      const button = event.target.closest('button'); if (!button) return;
      if (button.dataset.time) view.setTime(button.dataset.time);
      if (button.dataset.weatherPreview) view.setWeatherPreview(button.dataset.weatherPreview);
      if (button.dataset.seasonPreview) view.setSeasonPreview(button.dataset.seasonPreview);
      sync();
    };
    document.getElementById('twin-time-preview')?.addEventListener('click', click);
    document.getElementById('twin-preview-gear')?.addEventListener('click', () => window.chfOpenSettings('twin', 'twin-time-preview'));
    host.addEventListener('twinrebuilt', sync);
    sync();
    const hud = document.getElementById('twin-hud');
    const hudTimer = hud ? setInterval(() => {
      const stats = view.stats(); hud.textContent = `${stats.fps.toFixed(1)} fps · ${stats.drawCalls} draw calls`;
    }, 500) : null;
    // The live layer comes up on its own: a slow or absent Home Assistant never delays the
    // probe below, and a layer that fails never reaches this page's status line. The keeper
    // retries a layer that could not mount and re-reads the layout, so a wall never needs a reload.
    const idleQuery = new URLSearchParams(location.search);
    view.glance = mountGlance(document.getElementById('twin-glance-home'));
    view.idle = mountIdle(view, view.glance, {enabled: idleQuery.get('panel') === 'true',
      // Under test=1 the idle face waits for an explicit idle_ms, so long-running
      // scenarios on the panel never go idle mid-test (2^31-1 ms is setTimeout's ceiling).
      timeout: idleQuery.get('test') !== '1' ? 60000
        : idleQuery.has('idle_ms') ? Math.max(50, Number(idleQuery.get('idle_ms')) || 60000) : 2147483647});
    view.glanceSettings = mountGlanceSettings(view, view.glance, view.idle);
    view.energySettings = mountEnergySettings(view);
    view.stageSettings = mountStageSettings(view);
    view.neighbourhoodDrawer = mountNeighbourhoodDrawer(view);
    if (view.neighbourhoodEnabled) autoReadStyle(view,view.neighbourhood);
    view.weatherSettings = mountWeatherSettings(view);
    view.sound = mountSound(view);
    view.neighbourhoodControl = mountNeighbourhoodControl(view);
    view.timeScrub = mountTimeScrub(view, document.getElementById('twin-time-scrub'));
    view.nightBrightnessControl = mountNightBrightness(view, document.getElementById('twin-night-brightness'));
    const keeper = keepLive(view, { api: (path, options) => fetch(base() + path, options) });
    window.addEventListener('pagehide', () => { tierMenu(); keeper.stop(); clearInterval(hudTimer); view.dispose(); }, { once: true });
    const query = new URLSearchParams(location.search);
    if (query.get('probe') === '1') {
      let result;
      try {
        await new Promise(resolve => requestAnimationFrame(resolve));
        result = await view.runProbe(query.has('probe_s') ? Number(query.get('probe_s')) : 20);
        const posted = await fetch(base() + 'api/house/twin/perf', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(result),
        });
        if (!posted.ok) throw new Error(`Could not save the performance probe (HTTP ${posted.status}).`);
        window.__twinProbe = { ...result, posted: true };
      } catch (error) {
        window.__twinProbe = { ...result, posted: false, error: error.message || 'The performance probe failed.' };
        status.textContent = window.__twinProbe.error; status.hidden = false;
      } finally { sync(); }
    }
  } catch (error) { status.textContent = error.message || 'The house preview could not load.'; status.hidden = false; }
}
if (typeof document !== 'undefined') boot();
