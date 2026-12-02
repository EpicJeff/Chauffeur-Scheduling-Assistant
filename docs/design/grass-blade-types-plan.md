# Grass blade types — plan

Design: docs/design/grass-blade-types.md (approved 2026-12-01).

| # | Task | Maker |
|---|---|---|
| 1 | Contract: species table `static/twin/yard_grass_species.js`, field table types/labels/aliases, contract tests | Claude (done) |
| 2 | Engine: geometry from species, `grassShape` vec4, species colour uniform, geometry swap on look apply | Codex |
| 3 | Scale = blade width; coverage blade count; tier budget in triangles | Codex |
| 4 | Types: aliases in JS and Python, presets removed, type buttons show labels, demo seed | Codex |
| 5 | Blade counter in the Lawn look card (`view.grassStats()`) | Codex |
| 6 | Species look pass against the reference sheet (only numbers in the species table) | Gemini |
| 7 | Owner-house measurement and before/after pictures | Claude |

Tasks 2–5 are one Codex job, because they touch the same function (`buildGrass`, the shader
and the look apply).

## Interfaces (task 1, committed)

`yard_grass_species.js`: `GRASS_SPECIES`, `DEFAULT_SPECIES`, `MAX_COVERAGE_GAIN`,
`grassSpecies(type)`, `coverageBlades(species, scale)`, `bladeTriangles(species)`,
`clumpTriangles(species, blades)`, `leanStep(n)`, `bladeLayout(species, blades)`,
`speciesTop(species)`.

`yard_look_fields.json` lawn `type`: 8 `choices`, `labels`, `aliases`, default
`kentucky_bluegrass`. `lawn_presets` is removed.

## Engine rules (tasks 2–5)

- `bladeGeometry(species, blades)` uses `bladeLayout` and `species.rows`, and is cached by
  `type|blades`. For Kentucky bluegrass at 5 blades the position, normal and index buffers
  equal today's exactly.
- `grassShape` becomes a vec4: (t, b / blades, blade angle, base-lean coefficient). The shader
  reads the angle and the lean from it, and the literal `5.0` goes.
- New uniform `grassSpecies` (vec3, the species colour) multiplies `lawn` in the fragment
  shader before the tint. The program cache key stays `yard-grass-tiles-5`, or changes once.
  A species switch never compiles.
- Scale: the shader scales each blade's across-blade offset around that blade's root, not the
  clump's root offsets. The `grassShape` attribute gives the root offset, or a second
  attribute does. Today's look at Scale 1 is unchanged.
- `applyLawnLook` swaps `tile.geometry` on every tile when (type, coverage blades) changes, and
  disposes the old geometry when no tile uses it. This runs on live preview and on save.
- Budget: the tier's triangle budget is `lawnBlades × 15`. The clump budget is
  `floor(triangles / clumpTriangles(species, coverageBlades))`. The grass part key adds
  `[type, blades]` only when the clump triangles are not 15, so today's key stays the same.
- `fitGrassBounds` uses `speciesTop` instead of the hard-coded 0.36.
- `buildGrass` returns `bladesPerClump` and `trianglesPerClump`. The view gets
  `grassStats()`, which returns `{placed, drawnNow, triangles, limited, tier}` (blade counts).
- The card shows "Blades 1.84 M placed · 612 k drawn now · 1.1 M triangles", refreshed every
  500 ms while open. On Low it shows the existing note instead.

## Gate tests

`tests/test_twin_grass_species_js.py`, `tests/test_twin_yard_look.py`,
`tests/test_twin_yard_look_op.py`, `tests/test_twin_yard_look_cards_js.py`,
`tests/test_twin_yard_grass_js.py`, `tests/test_twin_grass_look_js.py`,
`tests/test_demo_capture.py`, `tests/test_twin_editor_history_js.py`.
