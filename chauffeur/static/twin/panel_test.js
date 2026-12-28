// Opt-in unattended measurements. Frame clocks, not frame counts alone, bound
// every stage: the wall may manage only one frame in five seconds.
export const STAGES = ['rest', 'orbit', 'orbit-half', 'empty', 'no-models', 'no-plants',
  'room', 'room-orbit', 'lamp', 'rest-again'];
const LIMIT = 60000, LOAD_LIMIT = 600000;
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

export function createPanelTest({id, tier, gpu, canvas, text, ready, settled, lightingState, stats, enter, save,
  now = () => performance.now(), memory = heap, gpuTimer = () => null,
  setTimer = setTimeout, clearTimer = clearTimeout, loadedAt = 0}) {
  const run = {id, tier, gpu: gpu || null, state:'waiting', stage:null, start_reason:null,
    load_ms:null, lighting_state:null, stages:[]};
  let done = false, busy = false, current = null, index = 0, deadline = null, waiting = null, serial = Promise.resolve();
  let saveFailed = false, saveWarning = false;
  const write = value => { text.textContent = value; };
  // Serial snapshots prevent an older response overwriting context loss. An
  // exhausted save leaves the test running and the final message honest.
  function persist() {
    const data = JSON.parse(JSON.stringify(run));
    const attempt = async () => {
      for (let i = 0; i < 3; ++i) {
        try { await save(data); saveFailed = false; return; } catch { /* Retry twice. */ }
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
    let failure;
    try { c.timer?.stop(); } catch (error) { failure = error; }
    for (const undo of c.undo.reverse()) { try { undo(); } catch (error) { failure ||= error; } }
    if (failure) throw failure;
  }
  async function fail(code = 'stage-error') {
    if (done) return;
    done = true; busy = false; clearTimer(waiting);
    const c = current;
    try { restore(); } catch { /* Keep the original failure and try every undo. */ }
    run.state = code === 'context-lost' ? 'context-lost' : code === 'stopped' ? 'stopped' : 'failed';
    run.failure_code = code;
    if (c) c.row.state = run.state === 'failed' ? 'failed' : run.state;
    await persist();
    write(`${code === 'context-lost' ? 'Graphics context lost' : code === 'stopped' ? 'Panel test stopped' : code === 'visibility-conflict' ? 'Panel test failed: visibility conflict' : 'Panel test failed'}${run.stage ? ` during ${run.stage}` : ' while loading'}.${saveFailed ? ' The numbers could not be saved.' : ' The last step is saved.'}`);
    canvas.removeEventListener('webglcontextlost', lost);
  }
  async function finishStage(limited = false) {
    if (!current || busy || done) return;
    busy = true;
    const c = current, at = now();
    try {
      c.gpu.push(...(c.timer?.read() || []));
      Object.assign(c.row, {state:'completed', frames:c.intervals.length, median_ms:median(c.intervals),
        mean_ms:mean(c.intervals), worst_ms:c.intervals.length ? Math.max(...c.intervals) : null,
        script_ms:mean(c.script), draws:mean(c.draws), triangles:mean(c.triangles),
        width:canvas.width, height:canvas.height, gpu_ms:mean(c.gpu), gpu_samples:c.gpu.length,
        memory:memory(), work:difference(c.baseline, counters(stats())),
        warmup_ms:c.measuring == null ? at-c.start : c.measuring-c.start,
        measure_ms:c.measuring == null ? 0 : at-c.measuring, elapsed_ms:at-c.start,
        settled:c.stage.settled?.() ?? settled(), limited});
      restore();
      await persist();
      if (done) return;
      index++; busy = false;
      await next();
    } catch { busy = false; await fail(); }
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
    const row = {stage:run.stage, state:'started'};
    run.stages.push(row);
    write(`Panel test: ${run.stage}\n${index+1} of 10${saveWarning ? '\nSome saves have failed; retrying.' : ''}`);
    await persist();
    if (done) return;
    const c = current = {row, undo:[], baseline:counters(stats()), start:now(), warmFrames:0,
      measuring:null, last:null, intervals:[], script:[], draws:[], triangles:[], gpu:[], timer:null, stage:{}};
    try {
      c.stage = enter(run.stage, {defer:undo => c.undo.push(undo)}) || {};
      if (done) return;
      c.timer = gpuTimer(); busy = false;
      if (c.stage.skipped) {
        Object.assign(row, {state:'skipped', skip_reason:c.stage.skipped});
        restore(); busy = true; await persist(); index++; busy = false; await next();
      } else deadline = setTimer(() => void finishStage(true), LIMIT);
    } catch (error) { busy = false; await fail(error?.code === 'visibility-conflict' ? error.code : 'stage-error'); }
  }
  async function checkLoad() {
    if (done || busy || run.state !== 'waiting') return;
    const at = now(), isSettled = ready() && settled();
    if (!isSettled && at-loadedAt < LOAD_LIMIT) return;
    clearTimer(waiting);
    run.start_reason = isSettled ? 'settled' : 'timeout'; run.load_ms = at-loadedAt;
    run.lighting_state = lightingState();
    await next();
  }
  const lost = () => void fail('context-lost');
  canvas.addEventListener('webglcontextlost', lost);
  write('Panel test: waiting for the house and lighting');
  waiting = setTimer(() => void checkLoad(), Math.max(0, LOAD_LIMIT-(now()-loadedAt)));
  void persist();
  return {
    get done() { return done; },
    beforeFrame(at) {
      if (done) return;
      if (run.state === 'waiting') { void checkLoad(); return; }
      if (!current || busy) return;
      try { current.stage.frame?.(at-current.start); current.timer?.begin(); }
      catch { void fail(); }
    },
    beforeDraw() { if (!done && !busy) current?.stage.beforeDraw?.(); },
    afterDraw() { current?.stage.afterDraw?.(); },
    afterFrame(at, scriptMs, drawn = true) {
      if (done || busy || !current) return;
      const c = current;
      c.timer?.end();
      const gpuValues = c.timer?.read() || [];
      if (!drawn) return;
      if (c.measuring == null) {
        ++c.warmFrames;
        if (c.warmFrames >= 3 && at-c.start >= 2000) { c.measuring = at; c.last = at; }
      } else {
        const s = stats();
        c.intervals.push(Math.max(0, at-c.last)); c.last = at;
        c.script.push(scriptMs); c.draws.push(s.drawCalls); c.triangles.push(s.triangles); c.gpu.push(...gpuValues);
        if (c.intervals.length >= 5 && at-c.measuring >= 5000 && (run.stage !== 'lamp' || (c.stage.settled?.() ?? settled())))
          void finishStage();
      }
      if (current && at-c.start >= LIMIT) void finishStage(true);
    },
    fail: error => fail(error?.code === 'visibility-conflict' ? error.code : 'stage-error'), stop: () => fail('stopped'),
  };
}

function largestRoom(plan) {
  let best = null, area = 0;
  for (const b of plan.buildings || []) for (const r of b.rooms || []) {
    const p = r.polygon || [];
    const size = Math.abs(p.reduce((sum, v, i) => { const q = p[(i+1)%p.length]; return sum+v[0]*q[1]-q[0]*v[1]; }, 0))/2;
    if (size > area) { area = size; best = {building:b.id, room:r.id}; }
  }
  return best;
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
  const room = largestRoom(view.plan);
  return (name, scope) => {
    const resumeIdle = view.idle?.suspend();
    if (resumeIdle) scope.defer(resumeIdle);
    const saved = view.saveView(), controls = view.controls, enabled = controls.enabled, auto = controls.autoRotate;
    const ratio = view.renderer3.getPixelRatio();
    scope.defer(() => {
      try { view.restoreView(saved); } finally { controls.enabled = enabled; controls.autoRotate = auto; }
    });
    view.cancelCameraMotion?.(); controls.enabled = false; controls.autoRotate = false;
    const inRoom = ['room','room-orbit','lamp'].includes(name);
    if (inRoom && !room) return {skipped:'no-room'};
    if (view.levels?.go(inRoom ? room : {level:'house'}, {immediate:true, idle:!inRoom}) === false)
      throw new Error('Panel test framing could not open the view.');
    const offset = view.camera.position.clone().sub(controls.target);
    if (name === 'orbit-half') {
      scope.defer(() => view.renderer3.setPixelRatio(ratio));
      view.renderer3.setPixelRatio(ratio*.5);
    }
    if (name === 'lamp') {
      const undo = view.live?.panelTestLamp?.(room);
      if (!undo) return {skipped:'no-baked-lamp'};
      scope.defer(undo);
    }
    const orbit = ['orbit','orbit-half','empty','no-models','no-plants','room-orbit'].includes(name);
    const hidden = [];
    let background, hidingBackground = false;
    const reveal = () => {
      for (const o of hidden.splice(0)) o.visible = true;
      if (hidingBackground) { view.scene.background = background; hidingBackground = false; }
    };
    scope.defer(reveal);
    let elapsed = 0;
    return {
      settled: () => view.lightingSettled(),
      frame(ms) { elapsed = ms; },
      beforeDraw() {
        const ms = elapsed;
        const angle = !orbit ? 0 : name === 'room-orbit' ? Math.sin(ms*.00015)*.18 : ms*.0001;
        const c = Math.cos(angle), s = Math.sin(angle), target = controls.target;
        view.camera.position.set(target.x+offset.x*c-offset.z*s, target.y+offset.y, target.z+offset.x*s+offset.z*c);
        view.camera.lookAt(target);
        // Apply after the viewer's visibility controllers, and restore before any
        // other consumer sees the scene. No tree mutation, masks or bake rebinding.
        const predicate = name === 'empty' ? () => true : name === 'no-models' ? models : name === 'no-plants' ? plants : null;
        if (!predicate) return;
        if (name === 'empty') { background = view.scene.background; hidingBackground = true; view.scene.background = null; }
        view.scene.traverse(o => {
          if (!(o.isMesh || o.isLine || o.isPoints || o.isSprite) || !o.visible) return;
          let hide = matches(o, predicate);
          // Baked draws batches alongside their source nodes. Their recorded
          // spans identify the sources without altering the visibility owner.
          const rows = o.userData?.snapRanges?.map(r => r.frameRow).filter(Boolean);
          if (rows?.length && name !== 'empty') {
            const targets = rows.map(r => name === 'no-models' && r.kind === 'model'
              || r.record?.node && matches(r.record.node, predicate)
              || name === 'no-plants' && r.record?.source?.name === 'lawn');
            if (targets.some(Boolean) && !targets.every(Boolean))
              throw Object.assign(new Error('A drawn batch mixes panel test visibility groups.'), {code:'visibility-conflict'});
            hide ||= targets.every(Boolean);
          }
          if (hide) {
            hidden.push(o); o.visible = false;
          }
        });
      },
      afterDraw:reveal,
    };
  };
}

export function mountPanelTest(host, view, save) {
  const text = document.createElement('div');
  text.className = 'twin-panel-test';
  // frame_meter.js is the sibling precedent; this read-only panel lets taps through.
  text.style.cssText = 'position:fixed;left:8px;top:8px;z-index:9999;font:12px/1.4 ui-monospace,Consolas,monospace;' +
    'color:#fff;background:rgba(0,0,0,.78);padding:8px 10px;border-radius:8px;white-space:pre-wrap;max-width:92vw;pointer-events:none';
  text.setAttribute('role', 'status'); host.appendChild(text);
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(v => v.toString(16).padStart(2,'0')).join('');
  const test = createPanelTest({id, tier:view.tier, gpu:view.renderer, canvas:view.renderer3.domElement, text,
    ready:() => view.ready, settled:() => view.lightingSettled(), lightingState:() => view.lightingStatus().state,
    stats:() => view.stats(), enter:createViewerStages(view), save,
    gpuTimer:() => createGpuTimer(view.renderer3.getContext())});
  const stop = test.stop;
  test.stop = () => { text.remove(); return stop(); };
  return test;
}
