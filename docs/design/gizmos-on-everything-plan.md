# Gizmos on everything: plan

Design: [gizmos-on-everything.md](gizmos-on-everything.md) (approved 2026-12-07).

## Seams

- `chauffeur/static/twin/editor/transform_caps.js`: `transformCaps(plan, ref)`, `transformOperation(plan, ref, delta)`,
  `transformOrigin(plan, record)`, `transformRecord(plan, ref)`. Lookup reuses `groupRecord` from `group_transform.js`.
  Operations reuse the multi-select engine (`transformOperations`) where it fits, extended with height, per-axis scale and tilt.
- Overlay layer (build fe689f): `static/twin/view_modes.js` exports `EDITOR_LAYER` (29) and `markEditorOverlay(obj)`.
  Re-mark anything recreated; raycasters `layers.enable(EDITOR_LAYER)`; no picking while `view.gameView()`.
  Layer 29 draws in its own pass after the scene, outside `overrideMaterial`.
- Tests: `chauffeur/tests/test_twin_transform_caps_js.py` (`caps` green at contract; `ops` is task 2's target).

## Tasks

| # | Task | Maker |
|---|---|---|
| 1 | Contract: transform_caps.js caps table and tests | Claude (EM) |
| 2 | Placed-thing operations: transformOperation/transformOrigin; model lamp `scale`; item and yard `elevation`/`scale_axes` through set_object | Codex |
| 3 | gizmo3d.js: the Unreal-style 3D gizmo, hover, drags, World/Local, ortho, overlay layer; replaces gizmo.js in scene_tools and fixtures.js | Gemini |
| 4 | Piece 1: look check, review, capabilities, version, land | Claude (EM) + reviewer |
| 5 | Structure caps and operations: buildings, rooms, porches, walls, openings, every roof, porch posts, stairs | Codex |
| 6 | Piece 2: look check, review, land | Claude (EM) + reviewer |
| 7 | Tilt for items and yard models: pitch/roll on items (yard objects already read `pitch`/`roll`), server, renderer, bake key, Properties, Argyle; X/Y rings | Codex |
| 8 | Piece 3: look check, review, land | Claude (EM) + reviewer |

Reviews go to the other maker: Gemini reviews Codex tasks; Codex reviews Gemini tasks.

## Task 2 detail (Codex)
- Make `python tests/test_twin_transform_caps_js.py ops` green without weakening it; keep `caps` green.
- Model lamp `scale`: `services/twin_fixtures.py` `_SHAPES['model']` and validation (0.05 to 20), `local_ops.js` fixture change whitelist,
  and the lamp model renderer (`static/twin/fixture_models.js`) applies it. If the lamp appears in the bake fingerprint, scale goes in too.
- Item and yard `elevation` and `scale_axes` via `set_object`: verify server acceptance; add them where missing.
- Line lights: moving or turning one drops `snap` and `anchors` (sets them to null), the same as the multi-select path.
- Gates: test_twin_transform_caps_js.py, test_twin_gizmo_js.py, test_twin_group_transform_js.py, test_twin_fixture_editor_js.py,
  test_twin_fixture_lights_js.py, test_twin_effect_fixtures.py.

## Task 3 detail (Gemini)
- Waits for fe689f to land on main (overlay layer); the EM syncs main first.
- New `static/twin/editor/gizmo3d.js` with the same outward API as `createGizmo`
  (`hit, begin, update, finish, draw, handles, active, key, typedValue, commit`), driven only by transform_caps.
- Look: X red, Y green, Z blue (plan axes; three.js y is up), yellow hover, constant 90 px screen size, depthTest false,
  renderOrder above the selection outlines (12+), MeshBasicMaterial, at most 16 draws, no textures.
- Measured: draws and triangles with a selection, and frame time during a drag on the demo house.
