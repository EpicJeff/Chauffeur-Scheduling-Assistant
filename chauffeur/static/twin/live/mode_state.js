// Shared by visualizations as well as the selector; strings retain the embed API.
export const MODE_STORAGE_KEY = 'chauffeur.twin.modes.v2';
export const LEGACY_MODE_STORAGE_KEY = 'chauffeur.twin.modes.v1';
const PRE_MOWING_MODES = ['lights', 'climate', 'energy', 'security'];
export const modeShows = (selection, id) => selection === 'all' || selection === id
  || (selection instanceof Set ? selection.has(id) : Array.isArray(selection) && selection.includes(id));
export const isAllModes = (selection, ids) => selection === 'all' || ids.every(id => modeShows(selection, id));

export function modeName(selection, ids) {
  if (isAllModes(selection, ids)) return 'all';
  return selection.size === 0 ? 'none' : selection.size === 1 ? [...selection][0] : 'custom';
}

export function readModes(ids) {
  try {
    const current = window.localStorage.getItem(MODE_STORAGE_KEY);
    const legacy = current === null;
    const saved = JSON.parse(legacy ? window.localStorage.getItem(LEGACY_MODE_STORAGE_KEY) : current);
    // Older All selections stored the visualization ids (some embeds included All).
    if (legacy && Array.isArray(saved) && PRE_MOWING_MODES.every(id => saved.includes(id)) &&
        saved.every(id => id === 'all' || PRE_MOWING_MODES.includes(id))) return new Set(ids);
    if (Array.isArray(saved) && saved.every(id => ids.includes(id))) return new Set(saved);
  } catch { /* Storage may be disabled, unavailable or corrupt. */ }
  return new Set(ids);
}

export function saveModes(selection) {
  try { window.localStorage.setItem(MODE_STORAGE_KEY, JSON.stringify([...selection])); }
  catch { /* The live controls still work without device storage. */ }
}
