// Editor viewport contract (docs/viewport_options_design.md, piece 2).
// Layers 30 (fixture sources) and 31 (pick proxies) are taken.
export const EDITOR_LAYER = 29;
export const VIEW_MODES = ['lit', 'unlit', 'wireframe', 'litwire', 'clay'];

// Editor overlays live on EDITOR_LAYER only, so Game view hides them by
// turning the layer off on the camera. Raycasters that pick an overlay
// (gizmo, handles) must enable EDITOR_LAYER themselves.
export function markEditorOverlay(object) {
  object?.traverse?.(o => o.layers.set(EDITOR_LAYER));
  return object;
}
