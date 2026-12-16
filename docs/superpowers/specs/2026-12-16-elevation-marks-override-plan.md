# Plan: elevation marks apply after pads

Design `2026-12-16-elevation-marks-override-design.md`. One piece.

## Task 1 (Codex): order swap everywhere, tests first

Files:
- `chauffeur/static/twin/twin_ground.js` `groundAt`: start at 0, run the pad loop as today, then `applyGradeMarks(plan.site.grade_marks, x, y, height)` last.
- `chauffeur/services/twin_terrain.py` `ground_at`: same order, `apply_grade_marks(marks, p, height)` after the pad loop.
- `chauffeur/static/twin/grass_lawn_texture.js`: mark layers `push` after pad layers (lines ~377 key list and ~501 raster layers) instead of `unshift`; the per-bin `groundAt` fallback inherits the order.
- `chauffeur/static/twin/bake/key_inputs.js` `generatorStamp`: `+ (plan?.site?.grade_marks?.length ? '+marks-over-pads-1' : '')`.
- Any other reader that composes marks and pads itself (search `applyGradeMarks`, `apply_grade_marks`, `gradeMarkBounds`) follows the same order.

Tests first (`chauffeur/tests/`): `test_twin_grade_marks.py` gains cases (point inside a flat pad: mark height at the point, pad height at/after the blend distance; line across a sloped pad; mark beside a sharp edge; no-mark lot unchanged) in JS and Python with parity; lawn raster agrees with `groundAt` with a mark inside a pad (`test_twin_grass_lawn_texture_js.py`); bake stamp suffix only with marks (`test_twin_bake_editor_keys_js.py`).

Gate: test_twin_grade_marks, test_twin_grade_mark_editor_js, test_twin_ground_js, test_twin_terrain, test_twin_sloped_ground, test_twin_grass_lawn_texture_js, test_twin_bake_editor_keys_js, test_twin_reference_slope_seed, test_twin_retaining_wall_js, test_twin_pad_corner_rows_js, test_twin_edit_parity_js, test_twin_yard_grass_js. Measure: `tests/test_twin_grade_marks.py --measure`.

## Task 2 (Claude): review by Gemini, look check, capabilities, version, land
