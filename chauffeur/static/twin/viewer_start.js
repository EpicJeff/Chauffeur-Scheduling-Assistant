// This chooser must stay small: the unchosen viewer is never imported.
import {QUALITY_STORAGE, viewerQuality} from './twin_tiers.js';

export function chosenViewer(search, storage) {
    let stored;
    try { stored = storage?.getItem(QUALITY_STORAGE); } catch {}
    return viewerQuality(search, stored) === 'cooked' ? 'cooked' : 'live';
}

if (typeof document !== 'undefined') {
    let storage;
    try { storage = localStorage; } catch {}
    if (chosenViewer(new URLSearchParams(location.search), storage) === 'cooked') {
        const {bootCooked} = await import('./cooked/viewer.js');
        await bootCooked();
    } else await import('./twin_view.js');
}
