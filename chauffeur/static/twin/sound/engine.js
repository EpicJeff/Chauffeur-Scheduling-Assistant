// The graph is born synchronously inside enable(), before any await, so its
// AudioContext unlock belongs to the enabling pointer/keyboard gesture.
import { SOUND_TYPES } from './types.js';

const FT = .3048, RAMP = .3;
const clamp = n => Math.max(0, Math.min(1, Number(n) || 0));
const target = (param, value, when) => param.setTargetAtTime(value, when, RAMP);
const lot = p => [p[0] / FT, -p[2] / FT, p[1] / FT];
const world = p => [p[0] * FT, p[2] * FT, -p[1] * FT];
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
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

export function createSoundEngine({tier = 'medium', getPlan = () => ({})} = {}) {
  const low = tier === 'low', budget = low ? 8 : 12;
  let ctx, master, compressor, room, modules, loading, disposed = false, enabled = false, volume = .7;
  let sourceCount = 0, mainMs = 0, overview = 1, lastPlan, lastRevision, wallListener, listenerIndoor = false, lastListener;
  const voices = new Map(), drivers = new Map(), occlusion = new Map(), retiring = new Map();
  const silenceRejection = promise => promise?.catch?.(() => {});
  function visibility() {
    if (!ctx || !enabled) return;
    silenceRejection(document.hidden ? ctx.suspend() : ctx.resume());
  }
  function retire(row) {
    row.voice.stop(ctx.currentTime);
    target(row.gain.gain, 0, ctx.currentTime);
    // Let the voice contract's stop ramp finish before releasing the routing.
    const release = () => {
      row.filter.disconnect(); row.gain.disconnect(); row.panner?.disconnect(); row.send.disconnect();
      retiring.delete(row);
    };
    retiring.set(row, {release, timer: setTimeout(release, 1500)});
  }
  function makeSource(source) {
    const type = SOUND_TYPES[source.type], voice = modules.createVoice(ctx, source.type, {seed: seedOf(source.id)});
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
    return {type: source.type, voice, filter, gain, send, panner, walls: null, indoor: null, at: null};
  }
  const engine = {
    async enable() {
      if (disposed) return;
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
      target(master.gain, volume * overview, ctx.currentTime);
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
      if (ctx) {
        for (const row of voices.values()) retire(row);
        // A suspended context freezes scheduled ramps. Disconnect retired
        // routing now so a quick re-enable cannot revive the previous mix.
        for (const {timer, release} of retiring.values()) { clearTimeout(timer); release(); }
        target(master.gain, 0, ctx.currentTime);
        silenceRejection(ctx.suspend());
      }
      voices.clear(); drivers.clear(); occlusion.clear(); wallListener = null; lastListener = null;
      sourceCount = 0; mainMs = 0;
    },
    setVolume(value) {
      volume = clamp(value);
      if (ctx && enabled) target(master.gain, volume * overview, ctx.currentTime);
    },
    update(frame) {
      if (!enabled || !modules || disposed || globalThis.document?.hidden) return;
      const started = performance.now(), when = ctx.currentTime;
      const {states = {}, stale = true, weather = {}, listener, cameraDistanceFt = 0, seconds = 0} = frame;
      if (!listener?.position) return;
      const plan = getPlan() || {}, position = lot(listener.position), revision = plan.revision ?? plan.rev ?? null;
      const changed = lastPlan !== plan || lastRevision !== revision;
      if (changed || !wallListener || distance(wallListener, position) > 1) {
        occlusion.clear(); wallListener = position; listenerIndoor = modules.isIndoor(plan, position);
        lastPlan = plan; lastRevision = revision;
      }
      const readings = modules.soundSources(plan, states, stale, weather, {seconds, low, drivers});
      sourceCount = readings.length;
      const candidates = readings.map(source => {
        const type = SOUND_TYPES[source.type];
        let walls = occlusion.get(source.id);
        if (walls === undefined) { walls = source.at ? modules.wallCrossings(plan, wallListener, source.at) : 0; occlusion.set(source.id, walls); }
        const range = source.at ? distance(position, source.at) : 0;
        const audible = type.level * source.t * .5 ** walls * (type.positional ? type.ref_ft / Math.max(type.ref_ft, range) : 1);
        return {source, walls, audible};
      }).sort((a, b) => b.audible - a.audible || a.source.id.localeCompare(b.source.id)).slice(0, budget);
      const keep = new Set(candidates.map(r => r.source.id));
      for (const [id, row] of voices) if (!keep.has(id)) { retire(row); voices.delete(id); }
      for (const {source, walls} of candidates) {
        let row = voices.get(source.id);
        if (row && row.type !== source.type) { retire(row); voices.delete(source.id); row = null; }
        if (!row) { row = makeSource(source); voices.set(source.id, row); }
        row.voice.set({t: source.t, size_ft: source.size_ft, roof: source.type === 'rain' && listenerIndoor ? 1 : 0, gust: source.gust ?? .5}, when);
        if (row.walls !== walls) {
          target(row.gain.gain, SOUND_TYPES[source.type].level * .5 ** walls, when);
          target(row.filter.frequency, 20000 * (600 / 20000) ** (Math.min(walls, 3) / 3), when);
          row.walls = walls;
        }
        const indoor = listenerIndoor && (source.indoor || SOUND_TYPES[source.type].indoor);
        if (row.indoor !== indoor) { target(row.send.gain, indoor ? .12 : 0, when); row.indoor = indoor; }
        if (row.panner && (!row.at || distance(row.at, source.at) > 1e-7)) {
          const p = world(source.at);
          if (row.panner.positionX) ['X', 'Y', 'Z'].forEach((axis, i) => target(row.panner['position' + axis], p[i], when));
          else row.panner.setPosition(...p);
          row.at = source.at;
        }
      }
      const ear = ctx.listener;
      if (!lastListener || ['position', 'forward', 'up'].some(k => listener[k].some((n, i) => n !== lastListener[k][i]))) {
        if (ear.positionX) for (const name of ['position', 'forward', 'up']) ['X', 'Y', 'Z'].forEach((axis, i) => target(ear[name + axis], listener[name][i], when));
        else { ear.setPosition(...listener.position); ear.setOrientation(...listener.forward, ...listener.up); }
        lastListener = {position: [...listener.position], forward: [...listener.forward], up: [...listener.up]};
      }
      const factor = 1 - .75 * Math.max(0, Math.min(1, (cameraDistanceFt - 150) / 250));
      if (factor !== overview || master.gain.value === 0) { overview = factor; target(master.gain, volume * overview, when); }
      mainMs = performance.now() - started;
    },
    stats() { return {enabled, voices: voices.size, sources: sourceCount, mainMs}; },
    dispose() {
      if (disposed) return;
      engine.disable(); disposed = true;
      globalThis.document?.removeEventListener('visibilitychange', visibility);
      for (const {timer, release} of retiring.values()) { clearTimeout(timer); release(); }
      if (ctx) { room.disconnect(); master.disconnect(); compressor.disconnect(); silenceRejection(ctx.close()); }
    },
  };
  return engine;
}
