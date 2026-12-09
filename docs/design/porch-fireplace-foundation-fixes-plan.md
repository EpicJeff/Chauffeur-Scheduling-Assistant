# Plan: porch fireplace and foundation fixes

Design: `docs/design/porch-fireplace-foundation-fixes.md`. One landing. Tests run from `chauffeur/` as plain scripts.

## Task 1: bump-out shed roof sides render (Gemini)
- Reproduce with the `twin-porch-fireplace` demo shot (`tools/demo_capture.py`, seed `seed_porch_fireplace`), bump-out placement, in the editor and the viewer, baked and unbaked.
- Find where `porch-fireplace-roof-fascia` (twin_generator.js, about line 5139) is lost after generation, and fix that stage.
- Test first: a case in `tests/test_twin_porch_fireplace_geometry_js.py` that runs the stage where the faces were lost and asserts the fascia survives, with outward faces.
- Bake stamp: change it only if baked receiving geometry changes.

## Task 2: fireplace Outside material (Codex)
- `static/twin/porch_fireplaces.js`: `PORCH_FIREPLACE.slots` and `porchFireplace()` materials gain `outside`.
- `services/twin_porch_fireplaces.py`: `SLOTS` gains `outside`.
- `static/twin/twin_generator.js` fireplace body (about lines 4600-5062):
  - Surround and upper buckets get only the porch-facing faces. Inset: local +Z front, plus both ±X sides. Bump-out: +Z front only.
  - Every other body face goes to a new `outsideParts` bucket: the inset back (-Z); the bump-out ±X sides, -Z back and underside soffit; and the prism walls whose outward normal is not porch-facing.
  - It is emitted with bake part `porch-fireplace-outside`. The material resolves from `materials.outside`, else `mat('siding')` / `surfaceRef('siding')`, the same way upper resolves today.
  - The finishes list (about line 630) gains the outside row.
- `static/twin/editor/porch_fireplace_shelf.js:126`: an Outside row, role `siding`, fallback label "From the house".
- Argyle: the fireplace op validation accepts `outside`, and the tool description in `services/agent_tools_v2.py` lists it.
- Bake stamp: `+porch-fireplaces-2` becomes `+porch-fireplaces-3` in `static/twin/bake/key_inputs.js`.
- Tests: extend `tests/test_twin_porch_fireplace_geometry_js.py`. Per placement, check which face normals land in surround, upper and outside, and that outside falls back to siding. Extend the Python fireplace tests for the slot.

## Task 3: foundation posts and beams split, world UVs (Gemini)
- `static/twin/twin_porch_foundation.js` `porchSupportGeometry` returns `posts` and `beams` (replacing `supports`). Every face gets world-scale feet UVs: sides use u along the face and v as height; caps use plan feet; round posts use arc length.
- `porchFoundation()` materials gain `beams: null`.
- `twin_generator.js` about line 3772 emits two meshes: `slot('posts','trim')` with bake part `foundation-posts`, and `slot('beams','trim')` with bake part `foundation-beams`.
- `services/twin_porches.py`: DEFAULT and the materials validation gain `beams`.
- Editor: `porch_foundation_shelf.js:64` and `selection_materials.js:94` show Posts and Beam rows.
- Argyle `set_porch_foundation`: the description lists `beams`.
- Bake stamp: add `+porch-posts-1` when any porch foundation is not `solid`.
- Tests: `tests/test_twin_porch_foundation_js.py` covers the split and checks that UV density is about 1 unit per foot on a long beam and on a tall post. `tests/test_twin_porch_foundation.py` covers beams validation.

## Task 4: captures, capabilities, version, final review, land (Claude, me)
