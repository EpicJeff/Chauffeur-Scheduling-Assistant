import { Vector3 } from 'three';
import { createSoundEngine } from './engine.js';
import { readSoundPrefs, writeSoundPrefs } from './prefs.js';
import { createMusicMirror } from './music.js';
import { registerModeControl } from '../live/modes.js';

// Viewer only. A remembered 'on' paints the control, but never unlocks audio
// until a pointer, touch or keyboard event supplies an activating gesture.
const GESTURES = ['pointerdown', 'pointerup', 'touchend', 'keydown'];
export function mountSound(view) {
  if (!document.getElementById('twin-modes')) return null;
  const volumeLabel = document.createElement('label'); volumeLabel.id = 'twin-sound-volume-label';
  volumeLabel.textContent = 'Environment volume ';
  const slider = document.createElement('input'); slider.id = 'twin-sound-volume'; slider.type = 'range';
  slider.min = '0'; slider.max = '1'; slider.step = '0.01'; slider.setAttribute('aria-label', 'Environment volume');
  volumeLabel.append(slider);
  const envToggle = document.createElement('button'); envToggle.id = 'twin-sound-env'; envToggle.type = 'button';
  const musicStatus = document.createElement('output'); musicStatus.id = 'twin-sound-music-status';
  musicStatus.setAttribute('role', 'status'); musicStatus.setAttribute('aria-live', 'polite'); musicStatus.hidden = true;
  const content = [envToggle, volumeLabel, musicStatus];
  let control = null;
  const prefs = readSoundPrefs();
  const music = createMusicMirror({context: () => engine.context(),
    onStatus(text) {
      const wasHidden = musicStatus.hidden;
      musicStatus.textContent = text; musicStatus.hidden = !text; control?.update();
      if (wasHidden && text) musicStatus.scrollIntoView?.({block: 'nearest'});
    }});
  const engine = createSoundEngine({tier: view.renderTier ?? view.tier, getPlan: () => view.plan, music});
  let stopped = false, active = false, generation = 0;
  let listening = false, keepOnClick = false, gestureEvent = null, toggleAttempted = false;
  const forward = new Vector3(), up = new Vector3();
  const listener = {position: [0, 0, 0], forward: [0, 0, -1], up: [0, 1, 0]};
  const frame = {listener};
  engine.setEnvironment(prefs.env); engine.setEnvVolume(prefs.envVolume);
  function paint() {
    volumeLabel.hidden = !prefs.on;
    slider.value = String(prefs.envVolume);
    if (envToggle) { envToggle.hidden = !prefs.on; envToggle.setAttribute('aria-pressed', String(prefs.env));
      envToggle.textContent = prefs.env ? 'Environment on' : 'Environment off'; }
    control?.update();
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
    music.setEnabled(true);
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
    if (prefs.on) control.showKey();
  }
  function volumeChanged() {
    prefs.envVolume = Math.max(0, Math.min(1, Number(slider.value) || 0));
    engine.setEnvVolume(prefs.envVolume); writeSoundPrefs(prefs);
  }
  function cancelToggle() { keepOnClick = false; gestureEvent = null; }
  function environmentClicked() {
    prefs.env = !prefs.env; engine.setEnvironment(prefs.env);
    writeSoundPrefs(prefs); paint();
  }
  control = registerModeControl(view, {id: 'sound', label: 'Sound', icon: 'speaker',
    pressed: () => prefs.on, toggle: clicked, key: () => ({content})});
  const toggle = control.button;
  envToggle.addEventListener('click', environmentClicked);
  slider.addEventListener('input', volumeChanged);
  toggle.addEventListener('pointerdown', prepareToggle); toggle.addEventListener('keydown', prepareToggle);
  toggle.addEventListener('pointercancel', cancelToggle);
  if (prefs.on) watchGesture();
  paint();
  return {
    update({states, stale, weather, camera, target, seconds, layout, machines, level = null}) {
      if (!active || stopped) return;
      camera.getWorldDirection(forward);
      up.set(0, 1, 0).applyQuaternion(camera.quaternion).normalize();
      target.toArray(listener.position); forward.toArray(listener.forward); up.toArray(listener.up);
      frame.states = states; frame.stale = stale; frame.weather = weather; frame.seconds = seconds;
      frame.layout = layout; frame.machines = machines; frame.level = level;
      frame.cameraDistanceFt = camera.position.distanceTo(target) / .3048;
      engine.update(frame);
    },
    stats: () => engine.stats(),
    context: () => engine.context(),
    stop() {
      if (stopped) return;
      stopped = true; ++generation; forgetGesture();
      control.stop(); slider.removeEventListener('input', volumeChanged);
      toggle.removeEventListener('pointerdown', prepareToggle); toggle.removeEventListener('keydown', prepareToggle);
      toggle.removeEventListener('pointercancel', cancelToggle);
      envToggle?.removeEventListener('click', environmentClicked);
      music.setEnabled(false); void music.dispose();
      engine.dispose();
    },
  };
}
