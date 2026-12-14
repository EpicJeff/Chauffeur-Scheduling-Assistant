// Sound source types for the twin (docs/design/twin-sounds.md). Shared contract
// between the engine (engine.js, sources.js) and the voices (voices.js).
//
// ref_ft: PannerNode refDistance in feet (inverse rolloff starts here).
// positional: false = a non-positional bed (rain, wind), no panner.
// indoor: true = always fed to the room impulse send.
// level: the type's gain at t = 1 before distance, walls and master volume.
export const SOUND_TYPES = Object.freeze({
  // Music is unit gain in its room; the engine uses gentle musicGain/musicCutoff, not panner roll-off.
  music: {ref_ft: 6, positional: true, indoor: false, level: 1, external: true},
  pump: {ref_ft: 8, positional: true, indoor: false, level: .35},
  pool_surface: {environment: true, ref_ft: 15, positional: true, indoor: false, level: .3},
  waterfall: {ref_ft: 10, positional: true, indoor: false, level: .8},
  sheer: {ref_ft: 10, positional: true, indoor: false, level: .6},
  fountain: {ref_ft: 8, positional: true, indoor: false, level: .5},
  deck_jet: {ref_ft: 8, positional: true, indoor: false, level: .45},
  spa_jet: {ref_ft: 6, positional: true, indoor: false, level: .45},
  bubbler: {ref_ft: 5, positional: true, indoor: false, level: .35},
  fire: {ref_ft: 6, positional: true, indoor: false, level: .55},
  gas_fire: {ref_ft: 5, positional: true, indoor: false, level: .35},
  steam: {ref_ft: 4, positional: true, indoor: false, level: .2},
  mist: {ref_ft: 4, positional: true, indoor: false, level: .25},
  mower: {ref_ft: 6, positional: true, indoor: false, level: .4},
  garage_door: {ref_ft: 6, positional: true, indoor: false, level: .45},
  fan: {ref_ft: 4, positional: true, indoor: true, level: .18},
  hvac: {ref_ft: 5, positional: true, indoor: true, level: .2},
  rain: {environment: true, ref_ft: 0, positional: false, indoor: false, level: .6},
  wind: {environment: true, ref_ft: 0, positional: false, indoor: false, level: .45},
});

// Voice contract, implemented by voices.js `createVoice(ctx, type, {seed})`:
//   returns {output: AudioNode, set(params, when), stop(when)}
//   - output: mono for positional types, stereo allowed for rain and wind.
//     The engine connects it to the type's panner / gains; a voice never
//     connects to ctx.destination itself.
//   - set({t, size_ft, roof, gust}, when): t 0..1 drive level (already eased by
//     the effect drivers), size_ft the visual size (fall height, jet height,
//     flame size), roof 0..1 how much the listener is under a roof (rain only),
//     gust 0..1 (wind only). Missing keys keep their last value. Changes ramp
//     with setTargetAtTime from `when` (ctx.currentTime when omitted).
//   - stop(when): ramps to silence and disconnects; the voice is not reused.
//   A voice at t = 0 is silent but alive; the engine stops voices it drops.
export const VOICE_PARAMS = Object.freeze(['t', 'size_ft', 'roof', 'gust']);
