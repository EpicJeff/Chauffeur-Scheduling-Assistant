// Generated voices. The engine owns type levels, positioning and routing.
import { SOUND_TYPES, VOICE_PARAMS } from './types.js';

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
const ceiling = Float32Array.from({length: 4097}, (_, i) => {
  const x = i / 2048 - 1, a = Math.abs(x);
  return Math.sign(x) * (a <= .8 ? a : .8 + .08 * Math.tanh((a - .8) / .08));
});
const T = ['t'], SIZE = ['size_ft'], T_SIZE = ['t', 'size_ft'], ROOF = ['roof'], GUST = ['gust'];
const EMPTY_PARAMS = Object.freeze({});
const touches = (keys, patch) => {
  for (const key of keys) if (key in patch) return true;
  return false;
};
const WATER = {
  waterfall: {body: .65, splash: .28, rate: 65, hz: 650},
  sheer: {body: .6, splash: .16, rate: 18, hz: 750},
  fountain: {body: .38, splash: .26, rate: 42, hz: 650},
  deck_jet: {body: .25, splash: .36, rate: 32, hz: 750},
  spa_jet: {body: .55, splash: .22, rate: 22, hz: 360},
  bubbler: {body: .38, splash: .16, rate: 40, hz: 420},
};

export function createVoice(ctx, type, {seed = 0} = {}) {
  if (!SOUND_TYPES[type]) throw new Error(`Unknown sound type ${type}`);
  // External media owns its input and lifecycle in music.js; never synthesize
  // a stand-in when Sendspin has no stream. Keep the routing voice contract.
  if (SOUND_TYPES[type].external) {
    const output = ctx.createGain();
    output.gain.value = 0;
    output.channelCount = 1; output.channelCountMode = 'explicit';
    return {output, set() {}, stop() { output.disconnect(); }};
  }
  const samples = kit(ctx), rng = random(seed), nodes = new Set(), sources = new Set();
  const own = node => { nodes.add(node); return node; };
  const gain = value => { const n = own(ctx.createGain()); n.gain.value = value; return n; };
  const filter = (kind, hz, q = .5) => {
    const n = own(ctx.createBiquadFilter()); n.type = kind; n.frequency.value = hz; n.Q.value = q; return n;
  };
  const master = gain(0), output = own(ctx.createWaveShaper());
  output.curve = ceiling; output.oversample = '2x'; master.connect(output);
  master.channelCount = output.channelCount = SOUND_TYPES[type].positional ? 1 : 2;
  master.channelCountMode = output.channelCountMode = 'explicit';
  let stopped = false, timer = null, next = ctx.currentTime, chainNext = null;
  const state = {t: 0, size_ft: 4, roof: 0, gust: .5};
  const clockState = {...state}, changes = [];
  const baseState = {...state}, timeline = [], controls = [];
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
  const ramp = type === 'hvac' ? 1.5 : type === 'garage_door' ? .15 : .12;
  const target = (param, value, when) => param.setTargetAtTime(value, when, ramp);
  const bind = (param, keys, value) => {
    param.value = value(state); controls.push({param, keys, value});
  };
  const sized = !!WATER[type] || type === 'fire' || type === 'gas_fire';
  bind(master.gain, sized ? T_SIZE : T, s => s.t * (sized ? .7 + .3 * clamp(s.size_ft / 12) : 1));
  function update(patch, when) {
    // Keep only the pending control timeline. Replaying dependent future targets
    // lets an earlier size change coexist with a later t change, without using
    // that future t as the level (or splash frequency) at the earlier time.
    while (timeline.length && timeline[0].when < ctx.currentTime) Object.assign(baseState, timeline.shift().params);
    if (timeline.at(-1)?.when === when) Object.assign(timeline.at(-1).params, patch);
    else { timeline.push({when, params: patch}); timeline.sort((a, b) => a.when - b.when); }
    for (const control of controls) {
      if (!touches(control.keys, patch)) continue;
      const s = {...baseState};
      control.param.cancelScheduledValues?.(when);
      for (const event of timeline) if (event.when <= when) Object.assign(s, event.params);
      target(control.param, control.value(s), when);
      for (const event of timeline) if (event.when > when) {
        Object.assign(s, event.params);
        if (touches(control.keys, event.params)) target(control.param, control.value(s), event.when);
      }
    }
  }
  const wobble = (amps, hz, depth) => {
    const lfo = oscillator(hz, true), amount = gain(depth);
    lfo.connect(amount); for (const amp of amps) amount.connect(amp.gain);
    return {lfo, amount};
  };
  let grainRate = () => 0, grainBand = null, grainSides = null;
  let grainGain = .3;
  if (WATER[type]) {
    const cfg = WATER[type];
    const body = layer('lowpass', cfg.hz, cfg.body);
    const splash = layer(type === 'sheer' ? 'bandpass' : 'highpass', 3200, cfg.splash, false, type === 'sheer' ? 1.75 : .5);
    grainBand = filter('bandpass', 3000, .6); grainBand.connect(master);
    if (type === 'bubbler') grainGain = .8;
    const bubble = type === 'spa_jet' ? wobble([body.amp], 6, .22) : null;
    grainRate = s => cfg.rate * s.t;
    bind(body.band.frequency, SIZE, s => cfg.hz * (1.15 - .5 * clamp(s.size_ft / 12)));
    bind(splash.band.frequency, T_SIZE, s => (type === 'sheer' ? 4000 : 5000) - 2500 * clamp(s.size_ft / 12) - 700 * s.t);
    bind(splash.amp.gain, SIZE, s => cfg.splash * (.7 + .6 * clamp(s.size_ft / 12)));
    if (bubble) bind(bubble.lfo.frequency, T, s => 4 + 5 * s.t);
  } else if (type === 'pump') {
    const motor = oscillator(50);
    motor.setPeriodicWave(ctx.createPeriodicWave(new Float32Array(6),
      new Float32Array([0, .28, .09, .13, 0, .09]), {disableNormalization: true}));
    motor.connect(master);
    noise().connect(filter('bandpass', 1100, 1.5)).connect(gain(.5)).connect(master);
    bind(motor.frequency, T, s => 50 + 70 * s.t);
  } else if (type === 'mower') {
    const motor = oscillator(160);
    motor.setPeriodicWave(ctx.createPeriodicWave(new Float32Array(4),
      new Float32Array([0, .32, .12, .06]), {disableNormalization: true}));
    motor.connect(master);
    const wobbleHz = oscillator(3 + rng() * 2, true), depth = gain(2);
    wobbleHz.connect(depth).connect(motor.frequency);
    layer('bandpass', 1500, .35, false, 1);
    bind(motor.frequency, T, s => 160 + 60 * s.t);
  } else if (type === 'garage_door') {
    const motor = oscillator(95); motor.type = 'sawtooth';
    motor.connect(filter('lowpass', 600)).connect(gain(.28)).connect(master);
    grainBand = filter('highpass', 2000); grainBand.connect(master);
    grainRate = s => s.t > 0 ? 16 : 0; grainGain = .5;
  } else if (type === 'fan') {
    const air = layer('lowpass', 700, .45), blade = wobble([air.amp], 4, .14);
    bind(blade.lfo.frequency, T, s => 4 + 8 * s.t);
    bind(blade.amount.gain, T, s => .14 * s.t);
  } else if (type === 'hvac') {
    layer('bandpass', Math.sqrt(250 * 1200), .65, false, Math.sqrt(250 * 1200) / (1200 - 250));
  } else if (type === 'pool_surface') {
    const bed = layer('lowpass', 400, .85); wobble([bed.amp], .2 + rng() * .4, .3);
    grainBand = filter('lowpass', 1400); grainBand.connect(master);
    grainRate = s => 5 * s.t; grainGain = .18;
  } else if (type === 'fire') {
    const bed = layer('lowpass', 350, .9); wobble([bed.amp], .35, .25);
    grainBand = filter('bandpass', 2300, .8); grainBand.connect(master);
    grainRate = s => s.t > 0 ? 2 + 13 * s.t : 0; grainGain = .65;
    bind(bed.band.frequency, SIZE, s => 500 - 300 * clamp(s.size_ft / 12));
  } else if (type === 'gas_fire') {
    layer('bandpass', 3000, .45); const rumble = layer('lowpass', 220, .65);
    bind(rumble.band.frequency, SIZE, s => 300 - 140 * clamp(s.size_ft / 12));
  } else if (type === 'steam' || type === 'mist') {
    const bed = layer('highpass', type === 'mist' ? 5000 : 2500, type === 'mist' ? .18 : .3);
    wobble([bed.amp], .15 + rng() * .15, type === 'mist' ? .04 : .06);
  } else if (type === 'rain') {
    const patter = layer('highpass', 2600, .32, true), roof = layer('lowpass', 6500, 0, true);
    grainSides = [filter('lowpass', 7000), filter('lowpass', 7000)];
    const merger = own(ctx.createChannelMerger(2)); merger.connect(master);
    grainSides[0].connect(merger, 0, 0); grainSides[1].connect(merger, 0, 1);
    grainBand = grainSides[0];
    grainRate = s => 120 * s.t; grainGain = .35;
    bind(patter.amp.gain, ROOF, s => .32 * (1 - s.roof));
    bind(roof.amp.gain, ROOF, s => .8 * s.roof);
    bind(roof.band.frequency, ROOF, s => 6500 - 5000 * s.roof);
    for (const band of grainSides) bind(band.frequency, ROOF, s => 7000 - 5500 * s.roof);
  } else if (type === 'wind') {
    const low = layer('bandpass', 400, .7, true), high = layer('bandpass', 2000, .24, true);
    const motion = wobble([low.amp, high.amp], .15, .05), second = oscillator(.15 * 1.618, true), sweep = gain(50);
    second.connect(motion.amount); second.connect(sweep);
    motion.lfo.connect(sweep); sweep.connect(low.band.frequency); sweep.connect(high.band.frequency);
    bind(motion.amount.gain, GUST, s => .0125 + .09 * s.gust);
    bind(motion.lfo.frequency, GUST, s => .06 + .24 * s.gust);
    bind(second.frequency, GUST, s => (.06 + .24 * s.gust) * 1.618);
    bind(sweep.gain, GUST, s => 20 + 75 * s.gust);
  }

  function grain(when, s) {
    const source = own(ctx.createBufferSource()), amp = gain(0);
    const chain = type === 'garage_door', crackle = type === 'fire', thump = type === 'rain' && rng() < s.roof * .3;
    const speed = crackle ? .7 + rng() : thump ? .7 + rng() * .6 : .5 + rng() * 1.17;
    const offset = crackle || chain ? 2.1 : thump ? 2.2 : 2;
    const duration = (crackle || chain ? .012 : thump ? .08 : .004) / speed;
    source.buffer = samples.mono; source.playbackRate.value = speed;
    amp.gain.value = grainGain * (.5 + rng() * .5);
    source.connect(amp).connect(grainSides ? grainSides[rng() < .5 ? 0 : 1] : grainBand); sources.add(source);
    source.onended = () => { release(source); release(amp); clean(); };
    source.start(when, offset, duration * speed); source.stop(when + duration);
  }
  function schedule(now = ctx.currentTime) {
    if (stopped) return;
    const end = now + .1;
    next = Math.max(next, now);
    while (next < end) {
      while (changes.length && changes[0].when <= next) Object.assign(clockState, changes.shift().params);
      const boundary = Math.min(end, changes[0]?.when ?? Infinity), rate = grainRate(clockState);
      if (rate <= 0) { chainNext = null; next = boundary; continue; }
      // Keep a periodic chain deadline across lookahead windows. Redrawing an
      // interval at each boundary could starve a 16 Hz train on a 50 ms tick.
      const event = type === 'garage_door' ? (chainNext ??= next + (.89 + rng() * .25) / rate)
        : next - Math.log(Math.max(1e-9, 1 - rng())) / rate;
      if (event >= boundary) { next = boundary; continue; }
      grain(event, clockState); next = event; chainNext = null;
    }
  }
  if (grainBand) { timer = globalThis.setInterval(schedule, 50); timer?.unref?.(); }
  return {
    output,
    set(params = EMPTY_PARAMS, when = ctx.currentTime) {
      if (stopped) return;
      let patch;
      for (let i = 0; i < VOICE_PARAMS.length; i++) {
        const key = VOICE_PARAMS[i], input = params[key];
        if (!Number.isFinite(input)) continue;
        const value = key === 'size_ft' ? clamp(input, 0, 100) : clamp(input);
        let latest = baseState[key];
        for (let j = timeline.length - 1; j >= 0; j--) if (key in timeline[j].params) {
          latest = timeline[j].params[key]; break;
        }
        if (value !== latest) (patch ??= {})[key] = value;
      }
      if (!patch) return;
      Object.assign(state, patch);
      when = Math.max(ctx.currentTime, when);
      if (grainBand) {
        changes.push({when, params: patch}); changes.sort((a, b) => a.when - b.when);
      }
      update(patch, when);
    },
    stop(when = ctx.currentTime) {
      if (stopped) return;
      stopped = true; if (timer !== null) globalThis.clearInterval(timer);
      // Cancel a future set that would otherwise reopen the retiring voice.
      master.gain.cancelScheduledValues?.(when);
      const release = type === 'hvac' ? 1.2 : .3;
      master.gain.setTargetAtTime(0, when, type === 'hvac' ? .2 : .025);
      for (const source of sources) source.stop(Math.max(when, ctx.currentTime) + release);
    },
  };
}
