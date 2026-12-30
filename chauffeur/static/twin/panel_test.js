import {roomAt} from './twin_floors.js';
import {hostPoint, freeObjectPoint} from './twin_hosts.js';
import {runFrame, floorPiece, floorPieceFrame} from './kitchen_runs.js';
// Opt-in unattended measurements. Frame clocks, not frame counts alone, bound
// every stage: the wall may manage only one frame in five seconds.
export const STAGES = ['rest', 'orbit', 'orbit-half', 'empty', 'no-models', 'no-plants',
  'room', 'room-look', 'room-walk', 'lamp', 'home-update', 'rest-again'];
const LIMIT = 60000, LOAD_LIMIT = 600000, ABSOLUTE_LOAD_LIMIT = 45*60000;
const WORK = {reflections:['steps','captures','swaps'], sum:['steps','tilesRebuilt','batches','restarts'],
  sun:['redraws','directCalls','directDraws','shadowDraws','shadowTriangles','shadowPasses']};
const mean = a => a.length ? a.reduce((s, v) => s + v, 0) / a.length : null;
const median = a => { const s = [...a].sort((a,b) => a-b), n = s.length; return n ? (s[Math.floor((n-1)/2)] + s[Math.floor(n/2)]) / 2 : null; };
function counters(stats) {
  const baked = stats.baked;
  return Object.fromEntries(Object.entries(WORK).map(([key, fields]) => {
    const group = baked?.[key === 'sun' ? 'daylight' : key];
    return [key, group ? Object.fromEntries(fields.map(f => [f, Number.isFinite(group[f]) ? group[f] : null])) : null];
  }));
}
function difference(before, after) {
  return Object.fromEntries(Object.keys(WORK).map(k => [k, before[k] && after[k]
    ? Object.fromEntries(WORK[k].map(f => [f, before[k][f] != null && after[k][f] != null
      ? Math.max(0, after[k][f] - before[k][f]) : null])) : null]));
}
function heap() {
  const m = performance.memory;
  return m ? Object.fromEntries(['usedJSHeapSize','totalJSHeapSize','jsHeapSizeLimit'].map(k => [k, Number.isFinite(m[k]) ? m[k] : null])) : null;
}

export function panelRunSnapshot(run, recorder) {
  const data=JSON.parse(JSON.stringify(run));
  delete data.blocks;
  if (!recorder) return data;
  try {
    data.blocks=JSON.parse(JSON.stringify(recorder.snapshot()));
    const encoder=new TextEncoder(), size=value=>encoder.encode(JSON.stringify(value)).byteLength;
    let bytes=size(data);
    // Retain totals even when individual stalls have to make room for the run.
    // Both lists are already small and in time order; bounded work only at save.
    while (bytes > 65536) {
      let list=null, index=-1, shortest=Infinity;
      for (const rows of [data.blocks.gl,data.blocks.script]) for (let i=0;i<rows.length;i++) {
        if (rows[i].ms < shortest) { list=rows; index=i; shortest=rows[i].ms; }
      }
      if (!list) { delete data.blocks; break; }
      bytes-=size(list[index])+(list.length > 1 ? 1 : 0);
      list.splice(index,1);
    }
  } catch { delete data.blocks; }
  return data;
}

// Queries are asynchronous. Never wait for the graphics chip, and never turn a
// missing/disjoint result into an estimate of GPU time.
export function createGpuTimer(gl) {
  const ext = gl?.getExtension('EXT_disjoint_timer_query_webgl2');
  if (!ext) return null;
  let current = null, pending = [];
  const end = () => { if (current) { gl.endQuery(ext.TIME_ELAPSED_EXT); pending.push(current); current = null; } };
  const read = () => {
    const disjoint = gl.getParameter(ext.GPU_DISJOINT_EXT), values = [], keep = [];
    for (const query of pending) {
      if (disjoint || gl.getQueryParameter(query, gl.QUERY_RESULT_AVAILABLE)) {
        if (!disjoint) {
          const ns = gl.getQueryParameter(query, gl.QUERY_RESULT);
          if (Number.isFinite(ns)) values.push(ns / 1e6);
        }
        gl.deleteQuery(query);
      } else keep.push(query);
    }
    pending = keep;
    return values;
  };
  return {
    begin() {
      // Bound queued query objects if the GPU stops answering.
      if (current || pending.length >= 16) return;
      current = gl.createQuery();
      if (current) gl.beginQuery(ext.TIME_ELAPSED_EXT, current);
    }, end, read,
    stop() { end(); for (const q of pending) gl.deleteQuery(q); pending = []; },
  };
}

export function createPanelTest({id, tier, gpu, canvas, text, ready, settled, lightingState, stats, enter, save, liveUpdates = () => ({count:0, ms:0}),
  plantCards = tier === 'baked' ? 'baked' : 'plain',
  lightingWaits = () => [], neighbourhood = () => ({enabled:false, showing:false}), streetSettled = () => true,
  now = () => performance.now(), memory = heap, gpuTimer = () => null, blockRecorder = null,
  setTimer = setTimeout, clearTimer = clearTimeout, loadedAt = 0}) {
  const run = {id, tier, plant_cards:null, gpu: gpu || null, state:'waiting', stage:null, start_reason:null,
    load_ms:null, frozen_ms:0, lighting_state:null, loading:[], stages:[]};
  let done = false, busy = false, current = null, index = 0, deadline = null, waiting = null, serial = Promise.resolve();
  let saveFailed = false, saveWarning = false;
  let bakedDropped = false, loadingTimer = null, lastWaitText = -Infinity;
  let loadLast = null, loadFrames = 0, loadIntervals = [], loadScript = [], loadStats = {}, loadBaseline = counters({});
  let lastLoadCheck=loadedAt, alive=0, freezeGrace=0;
  const blocked = () => { try { return blockRecorder?.blockedMs || 0; } catch { return 0; } };
  const waitCodes = () => [...lightingWaits(), ...(!streetSettled() ? ['street'] : [])];
  const waitWords = {'house':'house', 'first-picture':'first picture', 'compiling':'shaders',
    'rebuild':'house rebuild', 'plants':'plants', 'yard':'yard', 'house-settling':'house settling',
    'exposure':'exposure', 'baked-light':'baked light', 'handover':'lighting handover',
    'live-lighting':'live lighting', 'lighting':'lighting', 'street':'street'};
  function loadingRow() {
    try {
      const lighting = lightingState(), after = counters(loadStats);
      const row = {at_ms:Math.max(0, now()-loadedAt), frames:loadFrames,
        median_ms:median(loadIntervals), worst_ms:loadIntervals.length ? Math.max(...loadIntervals) : null,
        script_ms:mean(loadScript), draws:loadStats.drawCalls ?? null, triangles:loadStats.triangles ?? null,
        memory:memory(), lighting_state:typeof lighting === 'string' ? lighting : lighting.state,
        work:difference(loadBaseline, after), waiting_for:waitCodes()};
      run.loading.push(row);
      if (run.loading.length > 24) run.loading.splice(4, run.loading.length-24);
      loadFrames = 0; loadIntervals = []; loadScript = []; loadBaseline = after;
    } catch { /* Diagnostics must never stop a run. */ }
  }
  function waitingText(value) {
    if (now()-lastWaitText < 1000) return;
    lastWaitText = now();
    let codes = [];
    try { codes = waitCodes(); } catch {}
    write(value + '\nWaiting ' + Math.floor((now()-loadedAt)/60000) + ' min for: '
      + (codes.map(code => waitWords[code] || code).join(', ') || 'house'));
  }
  function sampleLoading() {
    if (done || run.state !== 'waiting') return;
    loadingRow(); void persist();
    loadingTimer = setTimer(sampleLoading, 30000);
  }
  const bakedShown = lighting => {
    const state = typeof lighting === 'string' ? lighting : lighting.state;
    return (state === 'ready' || state === 'partial') && !lighting.fullLow && !lighting.lightCover;
  };
  const lowWarning = 'Baked is not showing; this run does not count.';
  const write = value => { text.textContent = value + (bakedDropped ? '\n' + lowWarning : ''); };
  // Serial snapshots prevent an older response overwriting context loss. An
  // exhausted save leaves the test running and the final message honest.
  function captureLighting(target = run) {
    const scenery = neighbourhood();
    target.neighbourhood_showing = !!scenery.showing;
    if (target === run) target.neighbourhood_enabled = !!scenery.enabled;
    const lighting = lightingState();
    target.lighting_state = typeof lighting === 'string' ? lighting : lighting.state;
    if (typeof lighting === 'object') target.lighting_details = Object.fromEntries(
      ['reason','pieces','totalPieces','vertices','totalVertices','names','updating','tryingAgain','fullLow','lightCover','changed']
        .filter(key => lighting[key] !== undefined).map(key => [key, lighting[key]]));
    else delete target.lighting_details;
    if (target.lighting_details) {
      const reason = target.lighting_details.reason;
      if (typeof reason === 'string' && reason.length) target.lighting_details.reason = [...reason].slice(0,160).join('');
      else delete target.lighting_details.reason;
    }
  }
  function checkBaked() {
    if (tier !== 'baked' || run.state !== 'running' || bakedShown(lightingState())) return;
    bakedDropped = true;
    if (current) {
      captureLighting(current.row);
      current.lowLighting = {lighting_state:current.row.lighting_state, lighting_details:current.row.lighting_details};
    }
    write(`Panel test: ${run.stage}\n${index+1} of ${STAGES.length}`);
  }
  function persist() {
    const kind = typeof plantCards === 'function' ? plantCards() : plantCards;
    run.plant_cards = kind;
    captureLighting();
    const data = panelRunSnapshot(run,blockRecorder);
    const attempt = async () => {
      for (let i = 0; i < 3; ++i) {
        try { await save(data); saveFailed = false; return; } catch (error) {
          if ([400, 413, 422].includes(error?.status)) {
            const reduced = Object.fromEntries(['id','tier','gpu','state','stage','start_reason','load_ms','frozen_ms','failure_code','stages']
              .filter(key => data[key] !== undefined).map(key => [key, data[key]]));
            reduced.stages = data.stages.map(({lighting_details, ...row}) => row);
            try { await save(reduced); saveFailed = false; return; } catch {}
            break;
          }
        }
      }
      saveFailed = saveWarning = true;
    };
    serial = serial.then(attempt);
    return serial;
  }
  function restore() {
    clearTimer(deadline); deadline = null;
    if (!current) return;
    const c = current; current = null;
    c.row.blocked_ms=c.measuring == null ? 0 : Math.max(0,(c.measureEndBlocked ?? blocked())-c.blockBaseline);
    const live = liveUpdates(), count = live.count-c.live.count;
    Object.assign(c.row, {live_updates:count, live_update_ms:count ? (live.ms-c.live.ms)/count : null});
    let failure;
    try { c.timer?.stop(); } catch (error) { failure = error; }
    for (const undo of c.undo.reverse()) { try { undo(); } catch (error) { failure ||= error; } }
    if (failure) throw failure;
  }
  async function fail(code = 'stage-error') {
    if (done) return;
    if (run.state === 'waiting' && code === 'context-lost') loadingRow();
    done = true; busy = false; clearTimer(waiting); clearTimer(loadingTimer);
    const c = current;
    try { restore(); } catch { /* Keep the original failure and try every undo. */ }
    run.state = code === 'context-lost' ? 'context-lost' : code === 'stopped' ? 'stopped' : 'failed';
    run.failure_code = code;
    if (c) c.row.state = run.state === 'failed' ? 'failed' : run.state;
    await persist();
    write(code === 'baked-not-shown'
      ? `Panel test failed because Baked is not showing; ${saveFailed ? 'the details could not be saved' : 'the details are saved'}.`
      : `${code === 'context-lost' ? 'Graphics context lost' : code === 'stopped' ? 'Panel test stopped' : 'Panel test failed'}${run.stage ? ` during ${run.stage}` : ' while loading'}.${saveFailed ? ' The numbers could not be saved.' : ' The last step is saved.'}`);
    canvas.removeEventListener('webglcontextlost', lost);
  }
  async function stageFailed() {
    if (done || busy) return;
    busy = true;
    if (current) current.row.state = 'failed';
    try { restore(); } catch { busy = false; await fail(); return; }
    await persist();
    if (done) return;
    index++; busy = false; await next();
  }
  async function finishStage(limited = false) {
    if (!current || busy || done) return;
    busy = true;
    const c = current, at = now();
    c.measureEndBlocked=blocked();
    try {
      c.gpu.push(...(c.timer?.read() || []));
      const live = liveUpdates(), liveCount = live.count-c.live.count;
      Object.assign(c.row, c.stage.metrics, {live_updates:liveCount,
        live_update_ms:liveCount ? (live.ms-c.live.ms)/liveCount : null});
      Object.assign(c.row, {state:'completed', frames:c.intervals.length, median_ms:median(c.intervals),
        mean_ms:mean(c.intervals), worst_ms:c.intervals.length ? Math.max(...c.intervals) : null,
        script_ms:mean(c.script), draws:mean(c.draws), triangles:mean(c.triangles),
        width:canvas.width, height:canvas.height, gpu_ms:mean(c.gpu), gpu_samples:c.gpu.length,
        memory:memory(), work:difference(c.baseline, counters(stats())),
        warmup_ms:c.measuring == null ? at-c.start : c.measuring-c.start,
        measure_ms:c.measuring == null ? 0 : at-c.measuring, elapsed_ms:at-c.start,
        blocked_ms:c.measuring == null ? 0 : Math.max(0,c.measureEndBlocked-c.blockBaseline),
        settled:c.stage.settled?.() ?? settled(), limited});
      checkBaked();
      if (c.lowLighting) Object.assign(c.row, c.lowLighting);
      else captureLighting(c.row);
      try { restore(); } catch { c.row.state = 'failed'; busy = false; await fail(); return; }
      await persist();
      if (done) return;
      index++; busy = false;
      await next();
    } catch { busy = false; await stageFailed(); }
  }
  async function next() {
    if (done) return;
    if (index === STAGES.length) {
      done = true; run.state = 'finished';
      await persist();
      write(saveFailed ? 'Finished. The numbers could not be saved.' : 'Finished. The numbers are saved.');
      canvas.removeEventListener('webglcontextlost', lost);
      return;
    }
    busy = true;
    run.state = 'running'; run.stage = STAGES[index];
    const row = {stage:run.stage, state:'started', blocked_ms:0, live_updates:0, live_update_ms:null, mixed_hidden_triangles:0, mixed_kept_triangles:0};
    captureLighting(row);
    run.stages.push(row);
    write(`Panel test: ${run.stage}\n${index+1} of ${STAGES.length}${run.start_reason === 'timeout' ? '\nLoad wait limit reached; started before everything settled.' : ''}${saveWarning ? '\nSome saves have failed; retrying.' : ''}`);
    await persist();
    if (done) return;
    const c = current = {row, undo:[], baseline:{}, start:now(), warmFrames:0,
      measuring:null, last:null, intervals:[], script:[], draws:[], triangles:[], gpu:[], timer:null, stage:{}, live:liveUpdates()};
    try {
      c.baseline = counters(stats());
      c.stage = enter(run.stage, {defer:undo => c.undo.push(undo)}) || {};
      Object.assign(row, c.stage.metrics);
      if (done) return;
      c.timer = gpuTimer(); busy = false;
      if (c.stage.skipped) {
        Object.assign(row, {state:'skipped', skip_reason:c.stage.skipped});
        try { restore(); } catch { row.state = 'failed'; busy = false; await fail(); return; }
        busy = true; await persist(); index++; busy = false; await next();
      } else deadline = setTimer(() => void finishStage(true), LIMIT);
    } catch { busy = false; await stageFailed(); }
  }
  async function checkLoad() {
    if (done || busy || run.state !== 'waiting') return;
    const at = now(), houseSettled = ready() && settled(), street = !!streetSettled(), isSettled = houseSettled && street;
    const gap=Math.max(0,at-lastLoadCheck); lastLoadCheck=at;
    alive+=Math.min(gap,5000);
    if (gap > 5000) { run.frozen_ms+=gap-5000; freezeGrace=alive+30000; }
    const expired=at-loadedAt >= ABSOLUTE_LOAD_LIMIT || (alive >= LOAD_LIMIT && alive >= freezeGrace);
    const reschedule = () => { clearTimer(waiting); waiting=setTimer(()=>void checkLoad(),
      Math.max(1,Math.min(1000,ABSOLUTE_LOAD_LIMIT-(at-loadedAt)))); };
    if (tier === 'baked' && !bakedShown(lightingState())) {
      waitingText('Panel test: waiting for Baked. The house is still showing Low.');
      if (!expired) { reschedule(); return; }
      run.load_ms = at-loadedAt;
      await fail('baked-not-shown');
      return;
    }
    if (!isSettled && !expired) {
      waitingText(houseSettled ? 'Panel test: waiting for the street' : 'Panel test: waiting for the house, lighting and street');
      reschedule();
      return;
    }
    clearTimer(waiting); clearTimer(loadingTimer); loadingRow();
    run.start_reason = isSettled ? 'settled' : 'timeout'; run.load_ms = at-loadedAt;
    run.street_settled = street;
    if (!isSettled) write('Panel test: load wait limit reached; starting with unfinished house, lighting or street.');
    await next();
  }
  const lost = () => void fail('context-lost');
  canvas.addEventListener('webglcontextlost', lost);
  write(tier === 'baked' && !bakedShown(lightingState())
    ? 'Panel test: waiting for Baked. The house is still showing Low.'
    : 'Panel test: waiting for the house and lighting');
  waiting = setTimer(() => void checkLoad(), Math.max(1,Math.min(1000,ABSOLUTE_LOAD_LIMIT-(now()-loadedAt))));
  try { loadBaseline = counters(stats()); } catch {}
  loadingTimer = setTimer(sampleLoading, 30000);
  void persist();
  return {
    get done() { return done; },
    get saved() { return serial; },
    beforeFrame(at) {
      if (done) return;
      if (run.state === 'waiting') { void checkLoad(); return; }
      checkBaked();
      if (!current || busy) return;
      try { current.stage.frame?.(at-current.start); current.timer?.begin(); }
      catch { void stageFailed(); }
    },
    beforeDraw() { try { if (!done && !busy) { current?.stage.beforeDraw?.(); Object.assign(current?.row || {}, current?.stage.metrics); } } catch { void stageFailed(); } },
    afterDraw() { try { current?.stage.afterDraw?.(); } catch { void stageFailed(); } },
    afterFrame(at, scriptMs, drawn = true) {
      if (!done && run.state === 'waiting' && drawn) {
        try {
          loadStats = stats(); loadFrames++;
          if (loadLast != null) { loadIntervals.push(Math.max(0, at-loadLast)); if (loadIntervals.length > 600) loadIntervals.shift(); }
          loadLast = at; loadScript.push(scriptMs); if (loadScript.length > 600) loadScript.shift();
        } catch {}
        return;
      }
      if (done || busy || !current) return;
      checkBaked();
      try {
      const c = current;
      c.timer?.end();
      const gpuValues = c.timer?.read() || [];
      if (!drawn) return;
      if (c.measuring == null) {
        ++c.warmFrames;
        if (c.warmFrames >= 3 && at-c.start >= 2000) { c.measuring = at; c.last = at; c.blockBaseline=blocked(); }
      } else {
        const s = stats();
        c.intervals.push(Math.max(0, at-c.last)); c.last = at;
        c.script.push(scriptMs); c.draws.push(s.drawCalls); c.triangles.push(s.triangles); c.gpu.push(...gpuValues);
        if (c.intervals.length >= 5 && at-c.measuring >= 5000 && (run.stage !== 'lamp' || (c.stage.settled?.() ?? settled())))
          void finishStage();
      }
      if (current && at-c.start >= LIMIT) void finishStage(true);
      } catch { void stageFailed(); }
    },
    fail: () => stageFailed(), stop: () => fail('stopped'),
  };
}

export function contentRoom(plan) {
  const choices = [];
  for (const b of plan.buildings || []) {
    const counts = new Map();
    const add = room => { if (room) counts.set(room.id, (counts.get(room.id) || 0) + 1); };
    for (const item of [...(b.items || []), ...(b.lights || [])]) {
      if (item.state === 'ghost') continue;
      let point;
      try { point = item.host ? hostPoint(b, item.host, (item.offset || 0) + .01) : freeObjectPoint(b, item); } catch { continue; }
      const level = item.level || b.levels?.filter(l => l.elevation <= point[2]).sort((a,b) => b.elevation-a.elevation)[0]?.id;
      add((b.rooms || []).find(r => r.id === (item.host?.floor ?? item.host?.ceiling ?? item.room)) || roomAt(b, level, point));
    }
    for (const run of b.runs || []) {
      if (run.state !== 'ghost') add((floorPiece(run) ? floorPieceFrame(b, run) : runFrame(b, run))?.room);
    }
    for (const r of b.rooms || []) {
      const p = r.polygon || [];
      if (r.state === 'ghost' || p.length < 3) continue;
      const area = Math.abs(p.reduce((sum, v, i) => { const q = p[(i+1)%p.length]; return sum+v[0]*q[1]-q[0]*v[1]; }, 0))/2;
      choices.push({building:b.id, room:r.id, area, content:counts.get(r.id) || 0});
    }
  }
  choices.sort((a,b) => b.content-a.content || b.area-a.area || String(a.building).localeCompare(String(b.building)) || String(a.room).localeCompare(String(b.room)));
  return choices[0] || null;
}
const plants = o => {
  const d = o.userData || {};
  return d.kind === 'planting' || d.kind === 'bed_plant' || d.yardPart === 'plants' || d.yardPart === 'lawn'
    || d.yardPart === 'grass' || d.viewingTree || d.plantInstances || d.plantRenderCell || d.woodNear || d.woodPlants
    || [].concat(o.material || []).some(m => m.name === 'lawn' || m.userData?.grassUniforms || m.userData?.plantSurfaceMap || m.userData?.plantWind);
};
const models = o => { const d = o.userData || {}; return d.modelLod || d.modelRecord || d.modelMaterialKey || d.fixtureModel || d.fixtureModelBatch; };
function matches(o, predicate) { for (let p = o; p; p = p.parent) if (predicate(p)) return true; return false; }

export function createViewerStages(view) {
  const room = contentRoom(view.plan);
  return (name, scope) => {
    const resumeIdle = view.idle?.suspend();
    if (resumeIdle) scope.defer(resumeIdle);
    const saved = view.saveView(), controls = view.controls, enabled = controls.enabled, auto = controls.autoRotate;
    const ratio = view.renderer3.getPixelRatio();
    scope.defer(() => {
      try { view.restoreView(saved); } finally { controls.enabled = enabled; controls.autoRotate = auto; }
    });
    view.cancelCameraMotion?.(); controls.enabled = false; controls.autoRotate = false;
    const inRoom = ['room','room-look','room-walk','lamp'].includes(name);
    if (inRoom && !room) return {skipped:'no-room', metrics:{room_content:0}};
    if (view.levels?.go(inRoom ? room : {level:'house'}, {immediate:true, idle:!inRoom}) === false)
      throw new Error('Panel test framing could not open the view.');
    const offset = view.camera.position.clone().sub(controls.target);
    if (name === 'orbit-half') {
      scope.defer(() => view.renderer3.setPixelRatio(ratio));
      view.renderer3.setPixelRatio(ratio*.5);
    }
    if (name === 'lamp') {
      const undo = view.live?.panelTestLamp?.(room);
      if (!undo) return {skipped:'no-baked-lamp', metrics:{room_content:room?.content || 0}};
      scope.defer(undo);
    }
    const orbit = ['orbit','orbit-half','empty','no-models','no-plants'].includes(name);
    const hidden = [];
    let background, hidingBackground = false;
    const reveal = () => {
      for (const o of hidden.splice(0)) o.visible = true;
      if (hidingBackground) { view.scene.background = background; hidingBackground = false; }
    };
    scope.defer(reveal);
    const metrics = {mixed_hidden_triangles:0, mixed_kept_triangles:0, room_content:room?.content || 0};
    const predicate = name === 'empty' ? () => true : name === 'no-models' ? models : name === 'no-plants' ? plants : null;
    let dirty = true, objects = [], watched = [];
    const changed = () => { dirty = true; };
    const unwatch = () => { for (const o of watched) { o.removeEventListener?.('childadded', changed); o.removeEventListener?.('childremoved', changed); } watched = []; };
    scope.defer(unwatch);
    function refresh() {
      unwatch(); objects = [];
      metrics.mixed_hidden_triangles = metrics.mixed_kept_triangles = 0;
      view.scene.traverse(o => {
        watched.push(o); o.addEventListener?.('childadded', changed); o.addEventListener?.('childremoved', changed);
        if (!(o.isMesh || o.isLine || o.isPoints || o.isSprite)) return;
        let hide = matches(o, predicate);
        const ranges = o.userData?.snapRanges;
        if (ranges?.length && name !== 'empty') {
          let target = 0, other = 0;
          for (const range of ranges) {
            const r = range.frameRow || {};
            const hit = !range.frameRow && hide || name === 'no-models' && (r.kind === 'model' || range.panelModel)
              || r.record?.node && matches(r.record.node, predicate)
              || name === 'no-plants' && r.record?.source?.name === 'lawn';
            if (hit) target += range.count / 3; else other += range.count / 3;
          }
          hide = target >= other;
          if (target && other) {
            if (hide) metrics.mixed_hidden_triangles += other;
            else metrics.mixed_kept_triangles += target;
          }
        }
        if (hide) objects.push(o);
      });
      dirty = false;
    }
    if (predicate) refresh();
    const eye = view.camera.position.clone(), look = controls.target.clone().sub(eye);
    const roomBuilding = view.plan.buildings?.find(b => b.id === room?.building);
    const roomPolygon = roomBuilding?.rooms?.find(r => r.id === room?.room)?.polygon;
    const insideRoom = point => {
      if (!roomPolygon) return false;
      const angle = -(roomBuilding.rotation || 0)*Math.PI/180;
      const dx = point.x/.3048-(roomBuilding.position?.[0] || 0), dy = -point.z/.3048-(roomBuilding.position?.[1] || 0);
      const x = dx*Math.cos(angle)-dy*Math.sin(angle), y = dx*Math.sin(angle)+dy*Math.cos(angle);
      let inside = false;
      for (let i=0,j=roomPolygon.length-1;i<roomPolygon.length;j=i++) {
        const a=roomPolygon[i], b=roomPolygon[j];
        if ((a[1]>y)!==(b[1]>y) && x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]) inside=!inside;
      }
      return inside;
    };
    const horizontal = Math.hypot(look.x,look.z) || 1;
    let walkDistance = 0;
    // Sample the whole segment so a concave room cannot be crossed through a wall.
    if (name === 'room-walk') for (let d=.01;d<=1.00001;d+=.01) {
      const point = eye.clone(); point.x += look.x/horizontal*d; point.z += look.z/horizontal*d;
      if (!insideRoom(point)) break;
      walkDistance=d;
    }
    let elapsed = 0, lastUpdate = 0, updateTotal = 0;
    if (name === 'home-update') Object.assign(metrics, {updates:0, update_ms:null, update_worst_ms:null});
    return {
      metrics,
      settled: () => view.lightingSettled(),
      frame(ms) { elapsed = ms; },
      beforeDraw() {
        const ms = elapsed;
        const angle = name === 'room-look' ? Math.sin(ms*.0006)*.35 : orbit ? ms*.0001 : 0;
        const c = Math.cos(angle), s = Math.sin(angle), target = controls.target;
        view.camera.position.set(target.x+offset.x*c-offset.z*s, target.y+offset.y, target.z+offset.x*s+offset.z*c);
        if (name === 'room-look' || name === 'room-walk') {
          const distance = name === 'room-walk' ? walkDistance*(1-Math.cos(ms*.0008))/2 : 0;
          view.camera.position.set(eye.x+look.x/horizontal*distance, eye.y, eye.z+look.z/horizontal*distance);
          view.camera.lookAt(controls.target.clone().set(view.camera.position.x+look.x*c-look.z*s,
            eye.y+look.y, view.camera.position.z+look.x*s+look.z*c));
        } else view.camera.lookAt(target);
        if (name === 'home-update' && typeof view.live?.panelTestUpdate === 'function' && ms-lastUpdate >= 1000) {
          lastUpdate=ms;
          const start=performance.now(); view.live?.panelTestUpdate?.(); const cost=performance.now()-start;
          metrics.updates++; updateTotal+=cost; metrics.update_ms=updateTotal/metrics.updates;
          metrics.update_worst_ms=Math.max(metrics.update_worst_ms || 0,cost);
        }
        // Apply after the viewer's visibility controllers, and restore before any
        // other consumer sees the scene. No tree mutation, masks or bake rebinding.
        if (!predicate) return;
        if (dirty) refresh();
        if (name === 'empty') { background = view.scene.background; hidingBackground = true; view.scene.background = null; }
        for (const o of objects) if (o.visible) { hidden.push(o); o.visible = false; }
      },
      afterDraw:reveal,
    };
  };
}

export function panelTestNotice(host, message = '') {
  const text = document.createElement('div');
  text.className = 'twin-panel-test';
  // frame_meter.js is the sibling precedent; this read-only panel lets taps through.
  text.style.cssText = 'position:fixed;left:8px;top:8px;z-index:9999;font:12px/1.4 ui-monospace,Consolas,monospace;' +
    'color:#fff;background:rgba(0,0,0,.78);padding:8px 10px;border-radius:8px;white-space:pre-wrap;max-width:92vw;pointer-events:none';
  text.setAttribute('role', 'status'); host.appendChild(text);
  text.textContent = message;
  return text;
}

export function mountPanelTest(host, view, save, blockRecorder = null) {
  const text = panelTestNotice(host);
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(v => v.toString(16).padStart(2,'0')).join('');
  const test = createPanelTest({id, tier:view.tier, blockRecorder, plantCards:()=>view.plantCards, gpu:view.renderer, canvas:view.renderer3.domElement, text,
    ready:() => view.ready, settled:() => view.lightingSettled(), lightingWaits:() => view.lightingWaits(), streetSettled:() => view.streetSettled(), lightingState:() => view.lightingStatus(),
    neighbourhood:() => ({enabled:view.neighbourhoodEnabled, showing:!!(view.neighbourhood?.group.parent || view.neighbourhood?.capturing)}),
    stats:() => view.stats(), liveUpdates:() => view.live?.updateStats?.() || {count:0,ms:0}, enter:createViewerStages(view), save,
    gpuTimer:() => createGpuTimer(view.renderer3.getContext())});
  const stop = test.stop;
  test.stop = () => { text.remove(); return stop(); };
  return test;
}
