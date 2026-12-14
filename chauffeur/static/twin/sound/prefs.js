// Device-only Sound and environment preferences.
const volumeOf = value => value == null || String(value).trim() === '' || !Number.isFinite(Number(value))
  ? .5 : Math.max(0, Math.min(1, Number(value)));
export function readSoundPrefs(storage) {
  try {
    storage ??= globalThis.localStorage;
    return {on: storage?.getItem('chf.twin.sound') === 'on',
      env: storage?.getItem('chf.twin.soundEnv') === 'on',
      envVolume: volumeOf(storage?.getItem('chf.twin.soundEnvVolume'))};
  } catch { return {on: false, env: false, envVolume: .5}; }
}
export function writeSoundPrefs({on, env, envVolume}, storage) {
  try {
    storage ??= globalThis.localStorage;
    storage?.setItem('chf.twin.sound', on ? 'on' : 'off');
    storage?.setItem('chf.twin.soundEnv', env ? 'on' : 'off');
    storage?.setItem('chf.twin.soundEnvVolume', String(volumeOf(envVolume)));
  } catch { /* Private browsing may deny device storage; the current tab works. */ }
}
