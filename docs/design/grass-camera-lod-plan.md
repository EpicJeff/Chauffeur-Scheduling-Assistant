# Camera-centred lawn: plan

Design: `docs/design/grass-camera-lod.md` (approved 2026-12-07). Contract: `chauffeur/static/twin/grass_field.js`, tested by `chauffeur/tests/test_twin_grass_field_js.py`.

## Piece 1: camera-centred lawn and the new controls

1. **Contract** (EM). `grass_field.js`: look migration (`migrateLawnLook`, `lawnDensity`, `lawnWidthMm`, `widthGain`, log slider maps), the hierarchical lattice (`fieldLayout`, `cellHash`, `cellSeed`, `cellRoot`, `cellTurn`, `cellHeight`, `keepAt`, `widenAt`, `clumpScale`, `ringOwns`, `levelBlocks`) and the GLSL mirror `GRASS_FIELD_GLSL`.
2. **Lawn look units** (Codex). `yard_look_fields.json`, `yard_look.js`, `services/twin_yard_look.py`: `blades_per_sqft` and `width_mm` replace `density` and `scale`; stored old values migrate on read (JS and Python, same numbers as `migrateLawnLook`) and are rewritten on the next save. `editor/yard_look_cards.js`: log sliders with typed entry, units in the labels. The current renderer reads the new values (density share = blades/600 clamped, width gain from `widthGain`) until task 4 replaces it. Tests: `test_twin_yard_look.py`, `test_twin_grass_look_js.py`, `test_twin_grass_species_js.py`.
3. **Lawn texture** (Codex). New `static/twin/grass_lawn_texture.js`: one RGBA half-float `DataTexture` over the lot plus skirt (about 0.25 ft per texel, at most 2048 square): R signed distance to the nearest cover with its margin (feet, positive is open), G ground height, B sky exposure, A growth share across the skirt. Hidden pads draw as covers. Report the raster time on the owner-house fixture (target under 50 ms). Node tests against `grassCovers`, `groundAt` and the sky cover at sample points.
4. **GPU field** (Gemini). `yard_grass.js`: one `InstancedMesh` per level with a per-block `vec3` attribute (corner x, corner y, stride; divisor `BLOCK_CELLS^2`) refilled each frame from `levelBlocks` with a three frustum test; the vertex shader places the clump from `GRASS_FIELD_GLSL` and the lawn texture; density, width, cut and seed are uniforms (no rebuild); paver joints keep their CPU clumps; `grassStats` reports blades in view; the yard `grass` part key drops seed and density. Wind, seasons, wetness and tint unchanged.
5. **Far hand-off** (Gemini). The ground lawn material carries the blades' mean colour, tip lightening and patch variation, so the band where blades end shows no seam; tune `FIELD_MAX_WIDEN`, `FADE_RATIO` and the tier radii on screen.
9. **Grass distance** (Codex, owner ask). `blades_near_ft` / `blades_far_ft` look fields (null = tier), `lawnRadii(look, tier)` in `grass_field.js`, every tier radius read goes through it; one two-handle slider in the Lawn card with number boxes and Auto. Tests: field, look, look op, cards, GPU field.
6. **Piece 1 landing** (EM). Measure draws, main-pass triangles, the grass program's texture units, vertex instruction count, compile time and raster time before and after on the owner-house harness at High; screenshots of the default overview, a building focus and a close-up, plus a thin, short, dense look; independent review; capabilities entry; version; land as a piece.

## Piece 2: slow-frame guard

7. **Slow-frame guard** (Codex). Editor only: frame time while rendering continuously, ignoring loading and shader warm-up; under 10 fps for 3 s with the tab visible pauses rendering and shows an in-page panel naming the biggest costs, with lower-it, resume and open-card actions; no repeat for the same value after resume.
8. **Piece 2 landing** (EM). Review, demo shot, capabilities, version, land.
