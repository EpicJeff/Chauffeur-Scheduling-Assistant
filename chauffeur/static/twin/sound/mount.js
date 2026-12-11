import { Vector3 } from 'three';
import { createSoundEngine } from './engine.js';
import { readSoundPrefs, writeSoundPrefs } from './prefs.js';

// Viewer only. A remembered 'on' paints the control, but never unlocks audio
// until a pointer, touch or keyboard event supplies an activating gesture.
const GESTURES = ['pointerdown', 'pointerup', 'touchend', 'keydown'];
export function mountSound(view) {
  const root = document.getElementById('twin-sound');
  if (!root) return null;
  const toggle = root.querySelector('#twin-sound-toggle'), slider = root.querySelector('#twin-sound-volume');
  const volumeLabel = root.querySelector('#twin-sound-volume-label');
  if (!toggle || !slider || !volumeLabel) return null;
  const prefs = readSoundPrefs(), engine = createSoundEngine({tier: view.tier, getPlan: () => view.plan});
  let stopped = false, active = false, generation = 0;
  let listening = false, keepOnClick = false, gestureEvent = null;
  const forward = new Vector3(), up = new Vector3();
  const listener = {position: [0, 0, 0], forward: [0, 0, -1], up: [0, 1, 0]};
  const frame = {listener};
  engine.setVolume(prefs.volume);
  function paint() {
    toggle.setAttribute('aria-pressed', String(prefs.on));
    volumeLabel.hidden = !prefs.on;
    slider.value = String(prefs.volume);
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
    engine.enable().then(() => {
      if (engine.running()) forgetGesture();
    }).catch(error => {
      if (stopped || token !== generation) return;
      prefs.on = false; active = false; forgetGesture(); engine.disable(); writeSoundPrefs(prefs); paint();
      window.showGlobalAlert?.(error.message || 'Sound could not start.', 'error');
    });
    if (engine.running()) forgetGesture();
  }
  function firstGesture(event) {
    if (!prefs.on || stopped) return;
    if (toggle.contains(event.target) && !engine.running()) {
      // Its following native click belongs to this same enabling gesture.
      keepOnClick = true; gestureEvent = event;
    }
    enable();
  }
  function prepareToggle(event) {
    // A later activation is a fresh toggle, even if an earlier drag or key
    // gesture unlocked audio without producing a click.
    if (event !== gestureEvent) keepOnClick = false;
  }
  function clicked() {
    const turnOn = prefs.on && (keepOnClick || !engine.running());
    keepOnClick = false; gestureEvent = null;
    prefs.on = turnOn || !prefs.on; ++generation;
    if (prefs.on) { watchGesture(); enable(); }
    else { forgetGesture(); active = false; engine.disable(); }
    writeSoundPrefs(prefs); paint();
  }
  function volumeChanged() {
    prefs.volume = Math.max(0, Math.min(1, Number(slider.value) || 0));
    engine.setVolume(prefs.volume); writeSoundPrefs(prefs);
  }
  toggle.addEventListener('click', clicked); slider.addEventListener('input', volumeChanged);
  toggle.addEventListener('pointerdown', prepareToggle); toggle.addEventListener('keydown', prepareToggle);
  if (prefs.on) watchGesture();
  paint();
  return {
    update({states, stale, weather, camera, target, seconds}) {
      if (!active || stopped) return;
      camera.getWorldDirection(forward);
      up.set(0, 1, 0).applyQuaternion(camera.quaternion).normalize();
      target.toArray(listener.position); forward.toArray(listener.forward); up.toArray(listener.up);
      Object.assign(frame, {states, stale, weather, seconds, cameraDistanceFt: camera.position.distanceTo(target) / .3048});
      engine.update(frame);
    },
    stats: () => engine.stats(),
    stop() {
      if (stopped) return;
      stopped = true; ++generation; forgetGesture();
      toggle.removeEventListener('click', clicked); slider.removeEventListener('input', volumeChanged);
      toggle.removeEventListener('pointerdown', prepareToggle); toggle.removeEventListener('keydown', prepareToggle);
      engine.dispose();
    },
  };
}
