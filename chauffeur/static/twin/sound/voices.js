// Generated voices for twin sound types. Contract: sound/types.js.
// Placeholder until the synthesis task: every type is band-passed noise whose
// gain follows t, so the engine can be built and heard against the real seam.
import { SOUND_TYPES } from './types.js';

const noiseBuffers = new WeakMap();
function noise(ctx) {
  let buffer = noiseBuffers.get(ctx);
  if (!buffer) {
    buffer = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let seed = 1;
    for (let i = 0; i < data.length; i++) { seed = (seed * 16807) % 2147483647; data[i] = seed / 1073741823.5 - 1; }
    noiseBuffers.set(ctx, buffer);
  }
  return buffer;
}

const CENTRE_HZ = {pump: 120, pool_surface: 900, rain: 3000, wind: 400, fire: 700, gas_fire: 2500};

export function createVoice(ctx, type, {seed = 0} = {}) {
  if (!SOUND_TYPES[type]) throw new Error(`Unknown sound type ${type}`);
  const source = ctx.createBufferSource(), band = ctx.createBiquadFilter(), gain = ctx.createGain();
  source.buffer = noise(ctx); source.loop = true;
  band.type = 'bandpass'; band.frequency.value = CENTRE_HZ[type] || 1800; band.Q.value = .7;
  gain.gain.value = 0;
  source.connect(band).connect(gain);
  source.start(ctx.currentTime, (seed % 997) / 997 * 2);
  let stopped = false;
  return {
    output: gain,
    set(params = {}, when = ctx.currentTime) {
      if (stopped || typeof params.t !== 'number') return;
      gain.gain.setTargetAtTime(Math.max(0, Math.min(1, params.t)), when, .15);
    },
    stop(when = ctx.currentTime) {
      if (stopped) return;
      stopped = true;
      gain.gain.setTargetAtTime(0, when, .1);
      source.stop(when + .5);
      source.onended = () => { source.disconnect(); band.disconnect(); gain.disconnect(); };
    },
  };
}
