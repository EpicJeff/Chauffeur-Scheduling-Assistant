# Yard look controls: plan

Design: `yard-look-controls.md` (approved 2026-12-01).

## Contract (task 1, Claude, committed first)

- `chauffeur/static/twin/yard_look_fields.json`: field table + lawn presets (Python reads it).
- `chauffeur/static/twin/yard_look.js`: same table inline (`YARD_LOOK_FIELDS`, `LAWN_PRESETS`),
  `normalizeLook`, `resolvedLook`, `siteLook(plan)`, `lawnLookVector` -> `grassLook` vec4
  (height gain, scale, lean gain, variation; today = 1,1,1,1), `waterLookVectors` ->
  `waterLookA` (clarity gain, turbidity, caustics size gain, caustics gain; today 1,0,1,1) and
  `waterLookB` (wave gain, wave size gain, flow vx, flow vz ft/s; today 1,1,0,0),
  `waterGustGain(water, windMs)`, `applyYardLook(root, plan)` (sets those uniforms on any
  material whose `userData.grassUniforms` / `waterSurface` / `underwater` has them).
- `chauffeur/services/twin_yard_look.py`: `normalize`, `preset`, `apply(site, part, values, replace=)`.
- Test: `chauffeur/tests/test_twin_yard_look.py` (Python + JS, table sync, packing, applier).

## Tasks

| # | Task | Maker | Files |
|---|---|---|---|
| 1 | Contract | Claude | above |
| 2 | `set_yard_look` op, local op, editor cards with live preview, view wiring | Codex | `services/twin_model_ops.py`, `static/twin/editor/local_ops.js`, `static/twin/editor/house_materials.js` (+ new `editor/yard_look_cards.js`), `static/twin/twin_view.js`, demo shot |
| 3 | Grass look in the shader and tiles | Gemini | `static/twin/yard_grass.js`, `static/twin/twin_yard.js` (reuse key, low-tier lawn), shader tuning of presets |
| 4 | Water look in the shaders | Gemini | `static/twin/effects/water_surface.js`, `effects/underwater.js`, `effects/water_ripples.js` or the pool update (gusts), `twin_yard.js` (colour) |
| 5 | Browser check, numbers, before/after | Claude | screenshots in `shots/` (ignored) |

Reviews cross makers: Codex work reviewed by Gemini, Gemini work by Codex.

## Budgets each job reports

Draws, main-pass triangles, program count, fragment uniform vectors and samplers of the
grass, water surface and underwater programs (D3D11), before and after; triangles never
above today's per-tier grass budget; no new sampler; no recompile on slider moves.
