// The graph is born synchronously inside enable(), before any await, so its
// AudioContext unlock belongs to the enabling pointer/keyboard gesture.
import { SOUND_TYPES } from './types.js';

const FT = .3048, RAMP = .3, LISTENER_RAMP = .03;
const clamp = n => Math.max(0, Math.min(1, Number(n) || 0));
const target = (param, value, when) => param.setTargetAtTime(value, when, RAMP);
const lot = p => [p[0] / FT, -p[2] / FT, p[1] / FT];
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const AXES = ['X', 'Y', 'Z'], POSE = ['position', 'forward', 'up'];
const TYPE_KEYS = Object.keys(SOUND_TYPES);
const rankCandidates = (a, b) => b.audible - a.audible || a.source.id.localeCompare(b.source.id);
function impulse(ctx) {
  const buffer = ctx.createBuffer(2, Math.ceil(ctx.sampleRate * .6), ctx.sampleRate);
  let seed = 1;
  for (let channel = 0; channel < 2; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < data.length; i++) {
      seed = (seed * 16807) % 2147483647;
      data[i] = (seed / 1073741823.5 - 1) * Math.exp(-7 * i / data.length);
    }
  }
  return buffer;
}
function seedOf(id) {
  let seed = 0;
  for (const c of id) seed = Math.imul(seed, 31) + c.charCodeAt(0) | 0;
  return seed >>> 0;
}

export function createSoundEngine({tier = 'medium', getPlan = () => ({}), music = null} = {}) {
  const low = tier === 'low', budget = low ? 8 : 12;
  let ctx, master, compressor, room, modules, loading, disposed = false, enabled = false, volume = .7;
  let sourceCount = 0, mainMs = 0, overview = 1, lastPlan, lastRevision, wallListener, listenerIndoor = false, listenerValid = false;
  const lastListener = {position: [0, 0, 0], forward: [0, 0, 0], up: [0, 0, 0]};
  let masterTarget = null, suspendTimer = null;
  const voices = new Map(), drivers = new Map(), occlusion = new Map(), retiring = new Map();
  let occlusionGeneration = 0;
  const types = Object.fromEntries(TYPE_KEYS.map(type => [type, 0]));
  const stats = {enabled: false, voices: 0, sources: 0, mainMs: 0, types};
  const sourceArgs = {low, drivers, seconds: 0, layout: null, machines: null};
  const candidates = [], candidatePool = [], keep = new Set();
  let musicEnabled = true, musicId = null, musicSince = 0;
  const silenceRejection = promise => promise?.catch?.(() => {});
  function pruneOcclusion(row, id) {
    if (row.generation < occlusionGeneration) occlusion.delete(id);
  }
  function cancelSuspend() { clearTimeout(suspendTimer); suspendTimer = null; }
  function releaseRetiring() {
    for (const {timer, release} of retiring.values()) { clearTimeout(timer); release(); }
  }
  function applyMaster(force = false) {
    const value = volume * overview;
    if (force || value !== masterTarget) { target(master.gain, value, ctx.currentTime); masterTarget = value; }
  }
  function visibility() {
    if (!ctx || !enabled) return;
    silenceRejection(document.hidden ? ctx.suspend() : ctx.resume());
  }
  function retire(row) {
    row.voice.stop(ctx.currentTime);
    // HVAC owns its longer vent release; keep its routing gain steady for it.
    if (row.type !== 'hvac') target(row.gain.gain, 0, ctx.currentTime);
    // Let the voice contract's stop ramp finish before releasing the routing.
    const release = () => {
      row.filter.disconnect(); row.gain.disconnect(); row.panner?.disconnect(); row.send.disconnect();
      retiring.delete(row);
    };
    retiring.set(row, {release, timer: setTimeout(release, 1500)});
  }
  function makeSource(source) {
    const type = SOUND_TYPES[source.type], voice = source.type === 'music' && music
      ? music.createVoice(ctx, source) : modules.createVoice(ctx, source.type, {seed: seedOf(source.id)});
    const filter = ctx.createBiquadFilter(), gain = ctx.createGain(), send = ctx.createGain();
    filter.type = 'lowpass'; filter.frequency.value = 20000; gain.gain.value = 0; send.gain.value = 0;
    voice.output.connect(filter).connect(gain);
    let panner = null;
    if (type.positional) {
      panner = ctx.createPanner(); panner.panningModel = low ? 'equalpower' : 'HRTF';
      panner.distanceModel = 'inverse'; panner.refDistance = type.ref_ft * FT; panner.rolloffFactor = 1;
      // Avoid Web Audio's default maxDistance clamping our inverse model early.
      panner.maxDistance = 100000;
      gain.connect(panner).connect(master); panner.connect(send);
    } else { gain.connect(master); gain.connect(send); }
    send.connect(room);
    return {type: source.type, voice, filter, gain, send, panner, walls: null, indoor: null, at: null,
      params: {t: 0, size_ft: 1, roof: 0, gust: .5}};
  }
  const engine = {
    async enable() {
      if (disposed) return;
      cancelSuspend();
      // A paused release must never rejoin the fresh mix when audio resumes.
      releaseRetiring();
      if (!ctx) {
        const Audio = globalThis.AudioContext || globalThis.webkitAudioContext;
        if (!Audio) throw new Error('Sound is unavailable in this browser.');
        ctx = new Audio();
        try {
          master = ctx.createGain(); master.gain.value = 0;
          compressor = ctx.createDynamicsCompressor();
          master.connect(compressor).connect(ctx.destination);
          room = ctx.createConvolver(); room.buffer = impulse(ctx); room.connect(master);
          globalThis.document?.addEventListener('visibilitychange', visibility);
        } catch (error) { silenceRejection(ctx.close()); ctx = null; throw error; }
      }
      enabled = true;
      applyMaster(true);
      // Invoke resume in the gesture too; importing synthesis must not delay it.
      const unlocking = globalThis.document?.hidden ? ctx.suspend() : ctx.resume();
      loading ??= Promise.all([import('./sources.js'), import('./walls.js'), import('./voices.js')])
        .then(([sources, walls, voices]) => { modules = {...sources, ...walls, ...voices}; })
        .catch(error => { loading = null; throw error; });
      try { await Promise.all([unlocking, loading]); }
      catch (error) { engine.disable(); throw error; }
    },
    disable() {
      enabled = false;
      musicId = null;
      if (music?.stop) music.stop(); else music?.select(null);
      cancelSuspend();
      if (ctx) {
        for (const row of voices.values()) retire(row);
        target(master.gain, 0, ctx.currentTime);
        masterTarget = null;
        suspendTimer = setTimeout(() => {
          suspendTimer = null;
          if (!enabled && !disposed) silenceRejection(ctx.suspend());
        }, 1500);
      }
      voices.clear(); drivers.clear(); occlusion.clear(); wallListener = null; listenerValid = false;
      sourceCount = 0; mainMs = 0;
      candidates.length = 0; candidatePool.length = 0; keep.clear();
    },
    running() { return ctx?.state === 'running'; },
    context() { return ctx ?? null; },
    setMusicEnabled(value) {
      musicEnabled = !!value;
      if (!musicEnabled) { musicId = null; if (music?.stop) music.stop(); else music?.select(null); }
    },
    setVolume(value) {
      volume = clamp(value);
      if (ctx && enabled) applyMaster();
    },
    update(frame) {
      if (!enabled || !modules || disposed || globalThis.document?.hidden) return;
      const started = performance.now(), when = ctx.currentTime;
      const {states = {}, stale = true, weather = {}, listener, cameraDistanceFt = 0, seconds = 0} = frame;
      if (!listener?.position) return;
      const plan = getPlan() || {}, position = lot(listener.position), revision = plan.revision ?? plan.rev ?? null;
      const changed = lastPlan !== plan || lastRevision !== revision;
      if (changed) {
        // Keep the previous generation; prune absent sources only on plan changes.
        occlusion.forEach(pruneOcclusion);
      }
      if (changed || !wallListener || distance(wallListener, position) > 1) {
        ++occlusionGeneration; wallListener = position; listenerIndoor = modules.isIndoor(plan, position);
        lastPlan = plan; lastRevision = revision;
      }
      sourceArgs.seconds = seconds; sourceArgs.layout = frame.layout; sourceArgs.machines = frame.machines;
      sourceArgs.musicId = musicId;
      const readings = modules.soundSources(plan, states, stale, weather, sourceArgs);
      sourceCount = readings.length;
      candidates.length = readings.length;
      for (let i = 0; i < readings.length; i++) {
        const source = readings[i];
        const type = SOUND_TYPES[source.type];
        let occluded = occlusion.get(source.id);
        if (!occluded) {
          occluded = {walls: 0, at: [0, 0, 0], positioned: false, generation: -1};
          occlusion.set(source.id, occluded);
        }
        if (occluded.generation !== occlusionGeneration || occluded.positioned !== !!source.at ||
            source.at && distance(occluded.at, source.at) > 1) {
          occluded.walls = source.at ? modules.wallCrossings(plan, wallListener, source.at) : 0;
          if (source.at) for (let k = 0; k < 3; k++) occluded.at[k] = source.at[k];
          occluded.positioned = !!source.at; occluded.generation = occlusionGeneration;
        }
        const walls = occluded.walls;
        const range = source.at ? distance(position, source.at) : 0;
        const audible = type.level * source.t * .5 ** walls * (type.positional ? type.ref_ft / Math.max(type.ref_ft, range) : 1);
        const candidate = candidatePool[i] ??= {source: null, walls: 0, audible: 0};
        candidate.source = source; candidate.walls = walls;
        candidate.audible = audible * (voices.has(source.id) ? 1.25 : 1);
        candidates[i] = candidate;
      }
      candidates.sort(rankCandidates);
      // Hold an audible room for at least four seconds before a room handover.
      const heldMusic = musicId && when - musicSince < 4
        ? candidates.find(c => c.source.id === musicId && c.audible > .001) : null;
      // Reserve the external stream's slot; generated voices retain their rank.
      let count = 0, pickedMusic = null;
      for (let i = 0; i < candidates.length; i++) {
        const candidate = candidates[i];
        if (candidate.source.type === 'music') {
          if (!musicEnabled || !music || pickedMusic || candidate.audible <= .001 ||
              heldMusic && candidate !== heldMusic) continue;
          pickedMusic = candidate;
          continue;
        }
        candidates[count++] = candidate;
      }
      candidates.length = count;
      let selected = Math.min(budget - (pickedMusic ? 1 : 0), count);
      if (pickedMusic) candidates[selected++] = pickedMusic;
      keep.clear();
      for (let i = 0; i < selected; i++) keep.add(candidates[i].source.id);
      for (const [id, row] of voices) if (!keep.has(id)) { retire(row); voices.delete(id); }
      for (let i = 0; i < selected; i++) {
        const {source, walls} = candidates[i];
        let row = voices.get(source.id);
        if (row && row.type !== source.type) { retire(row); voices.delete(source.id); row = null; }
        if (!row) { row = makeSource(source); voices.set(source.id, row); }
        row.params.t = source.t; row.params.size_ft = source.size_ft;
        row.params.roof = source.type === 'rain' && listenerIndoor ? 1 : 0; row.params.gust = source.gust ?? .5;
        row.voice.set(row.params, when);
        if (row.walls !== walls) {
          target(row.gain.gain, SOUND_TYPES[source.type].level * .5 ** walls, when);
          target(row.filter.frequency, 20000 * (600 / 20000) ** (Math.min(walls, 3) / 3), when);
          row.walls = walls;
        }
        const indoor = listenerIndoor && (source.indoor || SOUND_TYPES[source.type].indoor);
        if (row.indoor !== indoor) { target(row.send.gain, indoor ? .12 : 0, when); row.indoor = indoor; }
        if (row.panner && (!row.at || distance(row.at, source.at) > 1e-7)) {
          if (row.panner.positionX) for (let i = 0; i < AXES.length; i++) {
            const param = row.panner['position' + AXES[i]];
            const value = (i === 0 ? source.at[0] : i === 1 ? source.at[2] : -source.at[1]) * FT;
            if (row.at === null) param.value = value; else target(param, value, when);
          }
          else row.panner.setPosition(source.at[0] * FT, source.at[2] * FT, -source.at[1] * FT);
          // Live machines mutate their reused coordinate arrays in place.
          // Keep a private snapshot so their next move can be detected.
          row.at ??= [0, 0, 0];
          for (let k = 0; k < 3; k++) row.at[k] = source.at[k];
        }
      }
      let musicSource = null;
      for (let i = 0; i < selected; i++) if (candidates[i].source.type === 'music') musicSource = candidates[i].source;
      if (musicSource?.id !== musicId) { musicId = musicSource?.id ?? null; musicSince = when; }
      music?.select(musicSource);
      const ear = ctx.listener;
      let poseChanged = !listenerValid;
      for (const name of POSE) for (let i = 0; i < AXES.length; i++) {
        if (listener[name][i] !== lastListener[name][i]) poseChanged = true;
      }
      if (poseChanged) {
        if (ear.positionX) for (const name of POSE) for (let i = 0; i < AXES.length; i++) ear[name + AXES[i]].setTargetAtTime(listener[name][i], when, LISTENER_RAMP);
        else { ear.setPosition(...listener.position); ear.setOrientation(...listener.forward, ...listener.up); }
        for (const name of POSE) for (let i = 0; i < AXES.length; i++) lastListener[name][i] = listener[name][i];
        listenerValid = true;
      }
      const factor = 1 - .75 * Math.max(0, Math.min(1, (cameraDistanceFt - 150) / 250));
      overview = factor; applyMaster();
      mainMs = performance.now() - started;
    },
    stats() {
      for (const type of TYPE_KEYS) types[type] = 0;
      for (const row of voices.values()) ++types[row.type];
      stats.enabled = enabled; stats.voices = voices.size; stats.sources = sourceCount; stats.mainMs = mainMs;
      return stats;
    },
    dispose() {
      if (disposed) return;
      engine.disable(); disposed = true;
      cancelSuspend();
      globalThis.document?.removeEventListener('visibilitychange', visibility);
      releaseRetiring();
      if (ctx) { room.disconnect(); master.disconnect(); compressor.disconnect(); silenceRejection(ctx.close()); }
    },
  };
  return engine;
}
