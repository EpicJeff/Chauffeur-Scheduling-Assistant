import { Vector3 } from 'three';
import { createSoundEngine } from './engine.js';
import { readSoundPrefs, writeSoundPrefs } from './prefs.js';
import { createMusicMirror } from './music.js';

// Viewer only. A remembered 'on' paints the control, but never unlocks audio
// until a pointer, touch or keyboard event supplies an activating gesture.
const GESTURES = ['pointerdown', 'pointerup', 'touchend', 'keydown'];
export function mountSound(view) {
  const root = document.getElementById('twin-sound');
  if (!root) return null;
  const toggle = root.querySelector('#twin-sound-toggle'), slider = root.querySelector('#twin-sound-volume');
  const volumeLabel = root.querySelector('#twin-sound-volume-label');
  if (!toggle || !slider || !volumeLabel) return null;
  const musicToggle = root.querySelector('#twin-sound-music'), musicStatus = root.querySelector('#twin-sound-music-status');
  const prefs = readSoundPrefs();
  const music = createMusicMirror({context: () => engine.context(),
    onStatus(text) { if (musicStatus) { musicStatus.textContent = text; musicStatus.hidden = !text; } }});
  const engine = createSoundEngine({tier: view.tier, getPlan: () => view.plan, music});
  let stopped = false, active = false, generation = 0;
  let listening = false, keepOnClick = false, gestureEvent = null, toggleAttempted = false;
  const forward = new Vector3(), up = new Vector3();
  const listener = {position: [0, 0, 0], forward: [0, 0, -1], up: [0, 1, 0]};
  const frame = {listener};
  engine.setVolume(prefs.volume);
  function paint() {
    toggle.setAttribute('aria-pressed', String(prefs.on));
    volumeLabel.hidden = !prefs.on;
    slider.value = String(prefs.volume);
    if (musicToggle) { musicToggle.hidden = !prefs.on; musicToggle.setAttribute('aria-pressed', String(prefs.music));
      musicToggle.textContent = prefs.music ? 'Music on' : 'Music off'; }
  }
  function forgetGesture() {
    for (const type of GESTURES) document.removeEventListener(type, firstGesture, true);
    listening = false;
  }
  function watchGesture() {
    if (listening) return;
    for (const type of GESTURES) document.addEventListener(type, firstGesture, true);
    listening = true;
  }
  function enable() {
    const token = ++generation;
    active = true;
    music.setEnabled(prefs.music); engine.setMusicEnabled(prefs.music);
    engine.enable().then(() => {
      if (engine.running()) {toggleAttempted = false; forgetGesture();}
    }).catch(error => {
      if (stopped || token !== generation) return;
      prefs.on = false; active = false; forgetGesture(); music.setEnabled(false); engine.disable(); writeSoundPrefs(prefs); paint();
      window.showGlobalAlert?.(error.message || 'Sound could not start.', 'error');
    });
    if (engine.running()) {toggleAttempted = false; forgetGesture();}
  }
  function firstGesture(event) {
    if (!prefs.on || stopped) return;
    // An off press must never resume a suspended context on pointerdown/up.
    // Only the initial remembered-on toggle gesture may unlock here.
    if (toggle.contains(event.target) && (engine.running() || toggleAttempted && !keepOnClick)) return;
    if (toggle.contains(event.target) && !engine.running() && !toggleAttempted) {
      // Its following native click belongs to this same enabling gesture.
      keepOnClick = true; gestureEvent = event; toggleAttempted = true;
    }
    enable();
  }
  function prepareToggle(event) {
    // A later activation is a fresh toggle, even if an earlier drag or key
    // gesture unlocked audio without producing a click.
    if (event !== gestureEvent) keepOnClick = false;
  }
  function clicked() {
    const turnOn = prefs.on && (keepOnClick || (!engine.running() && !toggleAttempted));
    keepOnClick = false; gestureEvent = null;
    prefs.on = turnOn || !prefs.on; ++generation;
    if (prefs.on) { toggleAttempted = true; watchGesture(); enable(); }
    else { toggleAttempted = false; forgetGesture(); active = false; music.setEnabled(false); engine.disable(); }
    writeSoundPrefs(prefs); paint();
  }
  function volumeChanged() {
    prefs.volume = Math.max(0, Math.min(1, Number(slider.value) || 0));
    engine.setVolume(prefs.volume); writeSoundPrefs(prefs);
  }
  function cancelToggle() { keepOnClick = false; gestureEvent = null; }
  function musicClicked() {
    prefs.music = !prefs.music; music.setEnabled(active && prefs.music); engine.setMusicEnabled(prefs.music);
    writeSoundPrefs(prefs); paint();
  }
  musicToggle?.addEventListener('click', musicClicked);
  toggle.addEventListener('click', clicked); slider.addEventListener('input', volumeChanged);
  toggle.addEventListener('pointerdown', prepareToggle); toggle.addEventListener('keydown', prepareToggle);
  toggle.addEventListener('pointercancel', cancelToggle);
  if (prefs.on) watchGesture();
  paint();
  return {
    update({states, stale, weather, camera, target, seconds, layout, machines}) {
      if (!active || stopped) return;
      camera.getWorldDirection(forward);
      up.set(0, 1, 0).applyQuaternion(camera.quaternion).normalize();
      target.toArray(listener.position); forward.toArray(listener.forward); up.toArray(listener.up);
      frame.states = states; frame.stale = stale; frame.weather = weather; frame.seconds = seconds;
      frame.layout = layout; frame.machines = machines;
      frame.cameraDistanceFt = camera.position.distanceTo(target) / .3048;
      engine.update(frame);
    },
    stats: () => engine.stats(),
    context: () => engine.context(),
    stop() {
      if (stopped) return;
      stopped = true; ++generation; forgetGesture();
      toggle.removeEventListener('click', clicked); slider.removeEventListener('input', volumeChanged);
      toggle.removeEventListener('pointerdown', prepareToggle); toggle.removeEventListener('keydown', prepareToggle);
      toggle.removeEventListener('pointercancel', cancelToggle);
      musicToggle?.removeEventListener('click', musicClicked);
      void music.dispose();
      engine.dispose();
    },
  };
}
