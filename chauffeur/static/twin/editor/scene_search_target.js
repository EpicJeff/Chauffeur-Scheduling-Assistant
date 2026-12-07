// Capture handlers yield only to typing in the search field.
export const isSceneSearchTarget = target => !!target?.closest?.('#scene-search-input');
