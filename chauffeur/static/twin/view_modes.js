// Editor viewport contract (docs/viewport_options_design.md, piece 2).
// Layers 28 (transform gizmo, drawn in a final screen pass after post-processing),
// 29 (editor overlays), 30 (fixture sources) and 31 (pick proxies) are taken.
export const GIZMO_LAYER = 28;
export const EDITOR_LAYER = 29;
export const VIEW_MODES = ['lit', 'unlit', 'wireframe', 'litwire', 'clay'];

// Editor overlays live on EDITOR_LAYER only, so Game view hides them by
// turning the layer off on the camera. Raycasters that pick an overlay
// (handles, fixtures, flags) must enable EDITOR_LAYER themselves.
export function markEditorOverlay(object) {
  object?.traverse?.(o => o.layers.set(EDITOR_LAYER));
  return object;
}

// Transform gizmo visuals live on GIZMO_LAYER only, kept out of every main,
// post-processing, reflection and overlay camera mask. twin_view.js draws
// GIZMO_LAYER once straight to the screen after the frame's final output,
// and skips it in Game view.
export function markGizmoOverlay(object) {
  object?.traverse?.(o => o.layers.set(GIZMO_LAYER));
  return object;
}
