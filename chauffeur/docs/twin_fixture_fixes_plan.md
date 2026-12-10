# Twin fixtures on models, line corners and covered shade: plan

Design: `docs/twin_fixture_fixes_design.md` (approved 2026-12-09). Each piece lands on its own, version bump and `system_capabilities.md` entry before its final review.

## Piece 1: line lights follow their corners

**Task 1 (Codex).** `static/twin/live/fixture_geometry.js` `linePieces(emitter)`:
- Split the path into straight runs (consecutive points; zero-length legs dropped). Each run gets `max(1, ceil(run / (4 ft)))` pieces, equal length within the run. Budget 8 pieces per fixture: while over budget, take one piece from the run with the most pieces whose pieces are shortest (ties: earliest run); a run never drops below 1. With more than 8 runs, the budget is the run count (every run lit).
- Each piece: `path` = its own two end points (a straight segment), `position` = midpoint, `width` = its length, `height` = `width_in / 12 ft`, `rotation` = `fixtureRotation(emitter, b - a)` from its own run, `t` = arc-length midpoint / total length.
- Consumers unchanged in shape: `fixture_glow.js` (tube per piece, keep the corner spheres between consecutive pieces so the tube stays closed), `real_lights.js`, `bake/fixture_terms.js` `rectPieces`, `bake/model_bricks.js`.
- `real_lights.js`: rows of one line keep together in `pickReal` order by sorting a line's pieces by the nearest piece's distance (so a line is either fully in the pool or loses its farthest pieces, never a middle one).
- Bake: move `BAKE_GENERATOR_VERSION` in `static/twin/bake/key_inputs.js` only for plans with a line fixture that has 3+ points (stamp suffix `+line-corners-1`), so other houses keep their bake.
- Tests first in `tests/test_twin_fixture_lights_js.py`: unequal L (3 ft + 11 ft), U, zig-zag of 10 short legs, a 40 ft straight line (8 pieces), the existing bend test unchanged. Each piece lies on the path, normal follows its run, piece count within budget, total width equals path length, palette `t` monotonic. Neighbours: `tests/test_twin_bake_fixtures_js.py`, `tests/test_twin_light_looks_js.py`, `tests/test_twin_model_bricks_js.py`, the key-inputs test.

## Piece 2: shade that matches

**Task 2 (Gemini).** One shade model in `static/twin/twin_view.js` `applyIndoorSky`, `static/twin/sky/look.js` `lookAt`, `static/twin/sky/weather_surface.js` (`lights_fragment_maps` cover block): sky visibility x white-balanced sky irradiance + the rest from the hemisphere ground bounce, for open, covered and vertical faces alike. Demo scene captures at 10:00, 13:00, 17:00; patch hue/chroma table before/after; draws and program counts. No new samplers or uniforms.

## Piece 3: lights on models, anchor rotation

**Task 3 (Codex).** Placement on any drawn surface: `static/twin/editor/library.js` `modelPartAt` returns `point` (building-local feet for building pieces, lot feet for site) and `normal` (lot frame) from the raycast face; `static/twin/editor/fixtures.js` `surface()` uses them for models and any other pick kind; fixtures placed on a model are anchored via `point_snap.js` `pointAnchor` (item kind). Tests: place point/spot/line/area on a house model item and a yard model, move the model, the fixture follows; a click on a model never falls to the ground.

**Task 4 (Codex).** Anchor rotation: `rotation_deg [pitch, yaw, roll]` in `static/twin/model_anchors.js` and `services/twin_model_anchors.py` (derive `dir`; old `dir`-only anchors read as roll 0); `static/twin/library_page/anchors_section.js` Position and Rotation fields plus quick buttons Down, Up, Front, Back, Left, Right; move/rotate gizmo on the selected anchor in the Library preview reusing `static/twin/editor/gizmo3d.js`.

## Piece 4: the TV screen is the light

**Task 5 (Codex).** Light anchor `shape` point/spot/line/area (`size` metres for area, `to` for line), validated both sides, emitted through `modelLightSources`; Library panel controls.

**Task 6 (Gemini).** Glow part: area light (anchor or placed fixture) names a model part; `fixture_glow.js` draws no quad then; the part's material gains emission = its base colour/map x light colour x brightness when on. Library and editor pickers. Captures off/on/dimmed/coloured, live and baked; draws, programs, texture units.

## Piece 5: preview fixture light in the editor

**Task 7 (Codex).** `static/twin/editor/light_preview.js`: `mountLightPreview(view, { getPlan })` returning `{ set(id, on), all(on), on(id), overflow() }`; resolves plan fixtures with `resolveEmitters` as if on (full output), drives `createRealLights` (created lazily on the first switch) plus `createFixtureGlow` and model lamp parts as `live/modes.js` draw does; re-resolves on plan change/undo/redo; warm at editor load; `stop()` on editor close. No HA, no plan writes, no bake key change. Tests first: switching sets pool lights from the fixture's values; edits re-resolve; overflow names fixtures past the tier quota; no pool before the first switch.

**Task 8 (Codex).** Switches: "Preview light" on the fixture card (`editor/selection_fields.js` / `cards.js`) and "Preview all fixtures" in the lighting bar (`editor/lighting.js`, template beside Day/Night/Now/Live); glow-only note on the card from `overflow()`. Tailwind rebuild if classes change. Night capture with demo fixtures off/on; draws, programs, texture units, frame time Low and High.
