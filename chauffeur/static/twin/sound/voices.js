// Generated voices. The engine owns type levels, positioning and routing.
import { SOUND_TYPES } from './types.js';

const buffers = new WeakMap();
const clamp = (x, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, x));
function random(seed) {
  let n = (Math.imul(Number(seed) >>> 0, 0x85ebca6b) ^ 0x9e3779b9) >>> 0 || 1;
  return () => { n ^= n << 13; n ^= n >>> 17; n ^= n << 5; return (n >>> 0) / 4294967296; };
}

function kit(ctx) {
  if (buffers.has(ctx)) return buffers.get(ctx);
  const rate = ctx.sampleRate, rng = random(173);
  // First two seconds loop as noise. The tail holds synthesized, windowed
  // droplets, crackle and roof thumps: each grain needs only source + gain.
  const mono = ctx.createBuffer(1, rate * 3, rate);
  const stereo = ctx.createBuffer(2, rate * 2, rate);
  const data = mono.getChannelData(0);
  for (let i = 0; i < rate * 2; i++) data[i] = rng() * 2 - 1;
  for (let ch = 0; ch < 2; ch++) {
    const row = stereo.getChannelData(ch);
    for (let i = 0; i < row.length; i++) row[i] = rng() * 2 - 1;
  }
  for (const [offset, duration, hz] of [[2, .004, 3000], [2.1, .012, 2300], [2.2, .08, 90]]) {
    const count = Math.floor(duration * rate), start = Math.floor(offset * rate);
    for (let i = 0; i < count; i++) {
      const u = i / count, envelope = Math.sin(Math.PI * u) ** 2 * Math.exp(-3 * u);
      data[start + i] = (offset === 2.1 ? rng() * 2 - 1 : Math.sin(2 * Math.PI * hz * i / rate)) * envelope;
    }
  }
  const value = {mono, stereo}; buffers.set(ctx, value); return value;
}

// Bounded normalization provides headroom before (and independently of) the
// engine's type level. One transfer curve is shared by all voices.
const ceiling = Float32Array.from({length: 4097}, (_, i) =>
  .88 * Math.tanh(1.4 * (i / 2048 - 1)) / Math.tanh(1.4));
const WATER = {
  waterfall: {body: .65, splash: .28, rate: 65, hz: 650},
  sheer: {body: .6, splash: .16, rate: 18, hz: 750},
  fountain: {body: .38, splash: .26, rate: 42, hz: 650},
  deck_jet: {body: .25, splash: .36, rate: 32, hz: 750},
  spa_jet: {body: .55, splash: .22, rate: 22, hz: 360},
  bubbler: {body: .12, splash: .025, rate: 40, hz: 420},
};

export function createVoice(ctx, type, {seed = 0} = {}) {
  if (!SOUND_TYPES[type]) throw new Error(`Unknown sound type ${type}`);
  const samples = kit(ctx), rng = random(seed), nodes = new Set(), sources = new Set();
  const own = node => { nodes.add(node); return node; };
  const gain = value => { const n = own(ctx.createGain()); n.gain.value = value; return n; };
  const filter = (kind, hz, q = .5) => {
    const n = own(ctx.createBiquadFilter()); n.type = kind; n.frequency.value = hz; n.Q.value = q; return n;
  };
  const master = gain(0), output = own(ctx.createWaveShaper());
  output.curve = ceiling; master.connect(output);
  master.channelCount = output.channelCount = SOUND_TYPES[type].positional ? 1 : 2;
  master.channelCountMode = output.channelCountMode = 'explicit';
  let stopped = false, timer = null, next = ctx.currentTime;
  const state = {t: 0, size_ft: 4, roof: 0, gust: .5};
  const clockState = {...state}, changes = [];
  const release = node => { node.disconnect(); nodes.delete(node); sources.delete(node); };
  const clean = () => { if (stopped && !sources.size) { for (const n of nodes) n.disconnect(); nodes.clear(); } };
  const start = (node, offset) => {
    sources.add(node); node.onended = () => { release(node); clean(); };
    if (offset === undefined) node.start(ctx.currentTime); else node.start(ctx.currentTime, offset);
    return node;
  };
  const noise = (stereo = false) => {
    const n = own(ctx.createBufferSource()); n.buffer = stereo ? samples.stereo : samples.mono;
    n.loop = true; n.loopStart = 0; n.loopEnd = 2; return start(n, rng() * 2);
  };
  const oscillator = (hz, phase = false) => {
    const n = own(ctx.createOscillator()); n.frequency.value = hz;
    if (phase && n.setPeriodicWave) {
      const angle = rng() * Math.PI * 2;
      n.setPeriodicWave(ctx.createPeriodicWave(new Float32Array([0, Math.sin(angle)]), new Float32Array([0, Math.cos(angle)])));
    }
    return start(n);
  };
  const layer = (kind, hz, level, stereo = false, q = .5) => {
    const band = filter(kind, hz, q), amp = gain(level);
    noise(stereo).connect(band).connect(amp).connect(master); return {band, amp};
  };
  const target = (param, value, when) => param.setTargetAtTime(value, when, .12);
  const wobble = (amps, hz, depth) => {
    const lfo = oscillator(hz, true), amount = gain(depth);
    lfo.connect(amount); for (const amp of amps) amount.connect(amp.gain);
    return {lfo, amount};
  };
  let update = () => {}, grainRate = () => 0, grainBand = null;
  let grainGain = .3;
  if (WATER[type]) {
    const cfg = WATER[type];
    const body = layer('lowpass', cfg.hz, cfg.body);
    const splash = layer(type === 'sheer' ? 'bandpass' : 'highpass', 3200, cfg.splash);
    grainBand = filter('bandpass', 3000, .6); grainBand.connect(master);
    if (type === 'bubbler') grainGain = .6;
    const bubble = type === 'spa_jet' ? wobble([body.amp], 6, .22) : null;
    grainRate = s => cfg.rate * s.t;
    update = (s, when) => {
      const height = clamp(s.size_ft / 12);
      target(body.band.frequency, cfg.hz * (1.15 - .5 * height), when);
      target(splash.band.frequency, (type === 'sheer' ? 4000 : 5000) - 2500 * height - 700 * s.t, when);
      target(splash.amp.gain, cfg.splash * (.7 + .6 * height), when);
      if (bubble) target(bubble.lfo.frequency, 4 + 5 * s.t, when);
    };
  } else if (type === 'pump') {
    const harmonics = [1, 2, 3, 5].map((multiple, i) => {
      const osc = oscillator(50 * multiple), amp = gain([.28, .09, .045, .02][i]);
      osc.connect(amp).connect(master); return {osc, multiple};
    });
    noise().connect(filter('lowpass', 160)).connect(master);
    update = (s, when) => { for (const {osc, multiple} of harmonics) target(osc.frequency, (50 + 70 * s.t) * multiple, when); };
  } else if (type === 'pool_surface') {
    const bed = layer('lowpass', 400, .85); wobble([bed.amp], .2 + rng() * .4, .3);
    grainBand = filter('lowpass', 1400); grainBand.connect(master);
    grainRate = s => 5 * s.t; grainGain = .18;
  } else if (type === 'fire') {
    const bed = layer('lowpass', 350, .9); wobble([bed.amp], .35, .25);
    grainBand = filter('bandpass', 2300, .8); grainBand.connect(master);
    grainRate = s => s.t > 0 ? 2 + 13 * s.t : 0; grainGain = .65;
    update = (s, when) => target(bed.band.frequency, 500 - 300 * clamp(s.size_ft / 12), when);
  } else if (type === 'gas_fire') {
    layer('bandpass', 3000, .45); const rumble = layer('lowpass', 220, .65);
    update = (s, when) => target(rumble.band.frequency, 300 - 140 * clamp(s.size_ft / 12), when);
  } else if (type === 'steam' || type === 'mist') {
    const bed = layer('highpass', type === 'mist' ? 5000 : 2500, type === 'mist' ? .18 : .3);
    wobble([bed.amp], .15 + rng() * .15, type === 'mist' ? .04 : .06);
  } else if (type === 'rain') {
    const patter = layer('highpass', 2600, .32, true), roof = layer('lowpass', 6500, 0, true);
    grainBand = filter('lowpass', 7000); grainBand.connect(master);
    grainRate = s => 120 * s.t; grainGain = .35;
    update = (s, when) => {
      target(patter.amp.gain, .32 * (1 - s.roof), when);
      target(roof.amp.gain, .8 * s.roof, when);
      target(roof.band.frequency, 6500 - 5000 * s.roof, when);
      target(grainBand.frequency, 7000 - 5500 * s.roof, when);
    };
  } else if (type === 'wind') {
    const low = layer('bandpass', 400, .7, true), high = layer('bandpass', 2000, .24, true);
    const motion = wobble([low.amp, high.amp], .15, .1), sweep = gain(100);
    motion.lfo.connect(sweep); sweep.connect(low.band.frequency); sweep.connect(high.band.frequency);
    update = (s, when) => {
      target(motion.amount.gain, .025 + .18 * s.gust, when);
      target(motion.lfo.frequency, .06 + .24 * s.gust, when);
      target(sweep.gain, 40 + 150 * s.gust, when);
    };
  }

  function grain(when, s) {
    const source = own(ctx.createBufferSource()), amp = gain(0);
    const crackle = type === 'fire', thump = type === 'rain' && rng() < s.roof * .3;
    const speed = crackle ? .7 + rng() : thump ? .7 + rng() * .6 : .5 + rng() * 1.17;
    const offset = crackle ? 2.1 : thump ? 2.2 : 2;
    const duration = (crackle ? .012 : thump ? .08 : .004) / speed;
    source.buffer = samples.mono; source.playbackRate.value = speed;
    amp.gain.value = grainGain * (.5 + rng() * .5);
    source.connect(amp).connect(grainBand); sources.add(source);
    source.onended = () => { release(source); release(amp); clean(); };
    source.start(when, offset, duration * speed); source.stop(when + duration);
  }
  function schedule() {
    if (stopped) return;
    const now = ctx.currentTime, end = now + .1;
    next = Math.max(next, now);
    while (next < end) {
      while (changes.length && changes[0].when <= next) Object.assign(clockState, changes.shift().params);
      const boundary = Math.min(end, changes[0]?.when ?? Infinity), rate = grainRate(clockState);
      if (rate <= 0) { next = boundary; continue; }
      const event = next - Math.log(Math.max(1e-9, 1 - rng())) / rate;
      if (event >= boundary) { next = boundary; continue; }
      grain(event, clockState); next = event;
    }
  }
  if (grainBand) { timer = globalThis.setInterval(schedule, 50); timer?.unref?.(); }
  return {
    output,
    set(params = {}, when = ctx.currentTime) {
      if (stopped) return;
      const patch = {};
      for (const key of ['t', 'size_ft', 'roof', 'gust']) if (Number.isFinite(params[key])) {
        patch[key] = key === 'size_ft' ? clamp(params[key], 0, 100) : clamp(params[key]);
      }
      if (!Object.keys(patch).length) return;
      Object.assign(state, patch);
      if (grainBand) {
        changes.push({when: Math.max(ctx.currentTime, when), params: patch}); changes.sort((a, b) => a.when - b.when);
      }
      const sized = WATER[type] || type === 'fire' || type === 'gas_fire';
      if ('t' in patch || (sized && 'size_ft' in patch)) {
        target(master.gain, state.t * (sized ? .7 + .3 * clamp(state.size_ft / 12) : 1), when);
      }
      const controls = WATER[type] ? ['t', 'size_ft'] : type === 'pump' ? ['t'] :
        type === 'fire' || type === 'gas_fire' ? ['size_ft'] : type === 'rain' ? ['roof'] : ['gust'];
      if (controls.some(key => key in patch)) update(state, when);
    },
    stop(when = ctx.currentTime) {
      if (stopped) return;
      stopped = true; if (timer !== null) globalThis.clearInterval(timer);
      // Cancel a future set that would otherwise reopen the retiring voice.
      master.gain.cancelScheduledValues?.(when);
      master.gain.setTargetAtTime(0, when, .025);
      for (const source of sources) source.stop(Math.max(when, ctx.currentTime) + .3);
    },
  };
}
