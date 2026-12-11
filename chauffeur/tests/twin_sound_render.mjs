// Browser-side OfflineAudioContext probe; served by test_twin_sound_render.py.
import {createVoice} from './voices.js';
import {SOUND_TYPES} from './types.js';

const db = value => 20 * Math.log10(Math.max(value, 1e-12));

export async function renderVoice({type, t, roof = 0, duration = 2, wav = false}) {
  const rate = 48000, channels = SOUND_TYPES[type].positional ? 1 : 2;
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
  let voice;
  const began = performance.now();
  try {
    voice = createVoice(ctx, type, {seed: 173});
    voice.output.connect(ctx.destination);
    voice.set({t, size_ft: 4, roof, gust: .5}, 0);
    const tick = () => { for (const callback of intervals.values()) callback(); };
    tick();
    const gates = [];
    // Register before startRendering: no suspension can be skipped by a fast render.
    for (let i = 1; i * .05 < duration; i++) {
      gates.push(ctx.suspend(i * .05).then(() => { tick(); return ctx.resume(); }));
    }
    const buffer = await ctx.startRendering();
    await Promise.all(gates);
    const wall_ms = performance.now() - began;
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
    voice?.stop();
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

globalThis.soundRender = {renderVoice, types: Object.keys(SOUND_TYPES)};
