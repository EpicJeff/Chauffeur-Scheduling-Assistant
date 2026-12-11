// Device-only sound preferences.
const volumeOf = value => Number.isFinite(Number(value)) ? Math.max(0, Math.min(1, Number(value))) : .7;
export function readSoundPrefs(storage) {
  try {
    storage ??= globalThis.localStorage;
    const raw = storage?.getItem('chf.twin.soundVolume');
    return {on: storage?.getItem('chf.twin.sound') === 'on', volume: raw == null || raw.trim() === '' ? .7 : volumeOf(raw),
      music: storage?.getItem('chf.twin.soundMusic') !== 'off'};
  } catch { return {on: false, volume: .7, music: true}; }
}
export function writeSoundPrefs({on, volume, music = true}, storage) {
  try {
    storage ??= globalThis.localStorage;
    storage?.setItem('chf.twin.sound', on ? 'on' : 'off');
    storage?.setItem('chf.twin.soundVolume', String(volumeOf(volume)));
    storage?.setItem('chf.twin.soundMusic', music ? 'on' : 'off');
  } catch { /* Private browsing may deny device storage; the current tab works. */ }
}
