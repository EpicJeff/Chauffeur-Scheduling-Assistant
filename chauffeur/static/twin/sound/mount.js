import { Vector3 } from 'three';
import { createSoundEngine } from './engine.js';
import { readSoundPrefs, writeSoundPrefs } from './prefs.js';

// Viewer only. A remembered 'on' paints the control, but never unlocks audio
// until a pointerdown (or the accessible toggle's click) supplies a gesture.
export function mountSound(view) {
  const root = document.getElementById('twin-sound');
  if (!root) return null;
  const toggle = root.querySelector('#twin-sound-toggle'), slider = root.querySelector('#twin-sound-volume');
  const volumeLabel = root.querySelector('#twin-sound-volume-label');
  if (!toggle || !slider || !volumeLabel) return null;
  const prefs = readSoundPrefs(), engine = createSoundEngine({tier: view.tier, getPlan: () => view.plan});
  let stopped = false, active = false, generation = 0;
  const forward = new Vector3(), up = new Vector3();
  const listener = {position: [0, 0, 0], forward: [0, 0, -1], up: [0, 1, 0]};
  const frame = {listener};
  engine.setVolume(prefs.volume);
  function paint() {
    toggle.setAttribute('aria-pressed', String(prefs.on));
    volumeLabel.hidden = !prefs.on;
    slider.value = String(prefs.volume);
  }
  function forgetGesture() { document.removeEventListener('pointerdown', firstGesture, true); }
  function enable() {
    const token = ++generation;
    active = true;
    engine.enable().catch(error => {
      if (stopped || token !== generation) return;
      prefs.on = false; active = false; engine.disable(); writeSoundPrefs(prefs); paint();
      window.showGlobalAlert?.(error.message || 'Sound could not start.', 'error');
    });
  }
  function firstGesture(event) {
    // The toggle handles its own click, including keyboard activation.
    if (toggle.contains(event.target)) return;
    forgetGesture();
    if (prefs.on && !stopped) enable();
  }
  function clicked() {
    forgetGesture(); prefs.on = !prefs.on; ++generation;
    if (prefs.on) enable(); else { active = false; engine.disable(); }
    writeSoundPrefs(prefs); paint();
  }
  function volumeChanged() {
    prefs.volume = Math.max(0, Math.min(1, Number(slider.value) || 0));
    engine.setVolume(prefs.volume); writeSoundPrefs(prefs);
  }
  toggle.addEventListener('click', clicked); slider.addEventListener('input', volumeChanged);
  if (prefs.on) document.addEventListener('pointerdown', firstGesture, true);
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
      engine.dispose();
    },
  };
}
