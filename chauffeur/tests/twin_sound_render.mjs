// Browser-side OfflineAudioContext probe, including all four machine voices;
// served by test_twin_sound_render.py. Type discovery keeps zero/one coverage.
import {createVoice} from './voices.js';
import {SOUND_TYPES} from './types.js';

// Only generated voices have a t=1 waveform. External music is tested with a stream.
const generatedTypes = Object.keys(SOUND_TYPES).filter(type => !SOUND_TYPES[type].external);
const db = value => 20 * Math.log10(Math.max(value, 1e-12));

export function renderVoice({type, ...options}) {
  return renderVoices({types: [type], ...options});
}

const COST_MIX = ['pump', 'pool_surface', 'waterfall', 'fire', 'rain', 'wind', 'fountain', 'spa_jet'];
export async function renderCost() {
  const results = [];
  for (const type of generatedTypes) {
    results.push(await renderVoices({types: [type], t: 1, duration: 10, cost: true}));
  }
  results.push(await renderVoices({types: COST_MIX, t: 1, duration: 10, cost: true}));
  return results;
}

export async function renderCostLive() {
  const results = [];
  for (const types of [...generatedTypes.map(type => [type]), COST_MIX]) {
    const baseline = await renderVoices({types, t: 1, duration: 10, costLive: true, silent: true});
    const result = await renderVoices({types, t: 1, duration: 10, costLive: true});
    results.push({...result, render_wall_ms: result.wall_ms, baseline_wall_ms: baseline.wall_ms,
      wall_ms: result.wall_ms - baseline.wall_ms});
  }
  return results;
}

async function renderVoices({types, t, roof = 0, duration = 2, wav = false, cost = false, costLive = false, silent = false}) {
  const type = types.length === 1 ? types[0] : 'mix_8';
  const rate = 48000, channels = types.some(kind => !SOUND_TYPES[kind].positional) ? 2 : 1;
  const ctx = new OfflineAudioContext(channels, Math.round(rate * duration), rate);
  const intervals = new Map(); let serial = 0;
  const savedSet = globalThis.setInterval, savedClear = globalThis.clearInterval;
  // Offline rendering races wall-clock timers. Drive the real voice's scheduler
  // at 50 ms audio-clock suspensions, so grains are measured too.
  globalThis.setInterval = (callback, ms) => {
    if (ms !== 50) throw Error(`Unexpected voice scheduler interval ${ms}`);
    const id = ++serial; intervals.set(id, callback); return id;
  };
  globalThis.clearInterval = id => intervals.delete(id);
  const voices = [], setupBegan = performance.now();
  try {
    // Match channel count and suspend overhead with a graph containing one silent gain.
    if (silent) { const gain = ctx.createGain(); gain.gain.value = 0; gain.connect(ctx.destination); }
    for (let i = 0; !silent && i < types.length; i++) {
      const voice = createVoice(ctx, types[i], {seed: 173 + i}); voices.push(voice);
      voice.output.connect(ctx.destination);
      voice.set({t, size_ft: 4, roof, gust: .5}, 0);
    }
    const tick = time => { for (const callback of intervals.values()) callback(time); };
    const gates = [];
    if (cost) {
      // Schedule the entire span through the real scheduler's explicit clock
      // argument. Rendering then runs uninterrupted, with no main-thread gates.
      for (let i = 0; i * .05 < duration; i++) tick(i * .05);
    } else {
      tick();
      // Register before startRendering: no suspension can be skipped by a fast render.
      for (let i = 1; i * .05 < duration; i++) {
        gates.push(ctx.suspend(i * .05).then(() => { tick(); return ctx.resume(); }));
      }
    }
    const setup_ms = performance.now() - setupBegan, began = performance.now();
    const buffer = await ctx.startRendering();
    await Promise.all(gates);
    const wall_ms = performance.now() - began;
    if (cost || costLive) return {type, types, t, duration, wall_ms, setup_ms};
    let peak = 0, sum = 0, count = 0;
    for (let ch = 0; ch < channels; ch++) {
      const row = buffer.getChannelData(ch);
      for (let i = 0; i < row.length; i++) {
        if (!Number.isFinite(row[i])) throw Error(`${type}: non-finite audio sample`);
        peak = Math.max(peak, Math.abs(row[i]));
        if (i >= rate * .5) { sum += row[i] ** 2; count++; }
      }
    }
    const result = {type, t, roof, duration, peak_dbfs: db(peak), rms_dbfs: db(Math.sqrt(sum / count)), wall_ms};
    if (wav) result.wav_base64 = encodeWav(buffer);
    return result;
  } finally {
    for (const voice of voices) voice.stop();
    globalThis.setInterval = savedSet; globalThis.clearInterval = savedClear;
  }
}

function encodeWav(buffer) {
  const channels = buffer.numberOfChannels, length = buffer.length;
  const bytes = new Uint8Array(44 + length * channels * 2), view = new DataView(bytes.buffer);
  const word = (offset, text) => { for (let i = 0; i < text.length; i++) bytes[offset + i] = text.charCodeAt(i); };
  word(0, 'RIFF'); view.setUint32(4, bytes.length - 8, true); word(8, 'WAVE'); word(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, channels, true);
  view.setUint32(24, buffer.sampleRate, true); view.setUint32(28, buffer.sampleRate * channels * 2, true);
  view.setUint16(32, channels * 2, true); view.setUint16(34, 16, true); word(36, 'data');
  view.setUint32(40, bytes.length - 44, true);
  const rows = Array.from({length: channels}, (_, ch) => buffer.getChannelData(ch));
  for (let i = 0; i < length; i++) for (let ch = 0; ch < channels; ch++) {
    const sample = Math.max(-1, Math.min(1, rows[ch][i]));
    view.setInt16(44 + (i * channels + ch) * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
  }
  let binary = '';
  for (let i = 0; i < bytes.length; i += 16384) binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return btoa(binary);
}

globalThis.soundRender = {renderVoice, renderCost, renderCostLive, types: generatedTypes};
