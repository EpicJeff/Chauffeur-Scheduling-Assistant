# Plan: shutters, window packages and transoms

Design: `window-shutters-packages.md`. Implementer: Codex for every code task. Reviews go to Gemini (Claude when Gemini is out). Claude does the look checks and the landing.

## Piece 1: Shutters

**Task 1. Shutter data, validation, card, materials, Argyle (Codex)**

- `services/twin_house_pieces.py shutters()` accepts `{style, width_ft?, dogs?}`:
  - style is one of `louvred|panel|flat_panel|board_batten|bahama`;
  - width_ft is null or 0.75 to 4;
  - dogs is a bool;
  - unknown keys are refused.
- `services/twin_edit.py`: summary labels per style. The `_value_words` for shutters uses the display names (Louvred, Raised panel, Flat panel, Board and batten, Bahama).
- `static/twin/editor/house_piece_fields.js`:
  - The style select keeps width and dogs when the style changes.
  - Shutter width: a number where 0 = automatic, stored as null.
  - Shutter dogs: a checkbox, shown only with shutters on.
  - Multi-select keeps working (`selectionFields` batches).
- Surface kind `shutter_hardware`:
  - Add it in `services/twin_surface_kinds.py` (KINDS and ITEM_PARTS opening) and `static/twin/surface_kinds.js`, with parity.
  - Builtin fallback `black_metal`.
- `static/twin/editor/library.js`: window material lines add `shutter` when shutters are on, and `shutter_hardware` when dogs are on.
- `services/agent_tools_v2.py`: the opening tool description names the new shutter fields.
- Tests:
  - `tests/test_twin_edit.py`: validation, summaries, the door kind dropping shutters.
  - `tests/test_twin_surface_kinds.py`: parity.
  - `tests/test_twin_item_slots.py`: window slot lines.
  - `tests/test_twin_shutters_js.py`: the card row keeps width and dogs.

**Task 2. Built-up shutter geometry (Codex)**

- `static/twin/house_pieces.js`: `shutterParts(opening, {tier, start, end, neighbours})` returns boxes and geometries per style and tier, as in the design. `shutterBoxes` stays as the footprint helper (the outer rectangle per side, now honouring width_ft and the package cap) so the clamp tests keep their meaning.
- `static/twin/twin_generator.js`: the shutter mount sits on the wall face (no 0.27 ft float). Parts are `shutter` and `shutter_hardware`, merged in the static batch.
- Tests in `tests/test_twin_shutters_js.py`, which must assert:
  - per-style part counts;
  - triangle budgets per tier (Louvred High ≤ 1000 a window, Medium ≤ 450, Low ≤ 24 per shutter);
  - the back face touches the wall face;
  - Bahama gives one panel;
  - dogs only on High and Medium;
  - snapRanges for both parts.

**Task 3. Piece 1 landing (Claude)**

- Look check on the default overview, building focus and a close-up, before and after.
- Triangle and draw counts.
- Capabilities entry, version bump, review, land with `--piece`.

## Piece 2: Window packages and transoms

**Task 4. Unit widths, wide-centre layout, centre type (Codex)**

- Fields `unit_widths` and `unit_types` go in `object_schema.json` and in validation (`services/twin_edit.py`, `services/twin_objects.py`, `services/twin_model_ops.py`).
- Rescale on width change, reset on panels change, and drop them on a kind change away from window.
- Card: Layout (Equal / Wide centre), Centre width, Centre type.
- Generator: unit placement and type.
- Argyle description.
- Tests: `tests/test_twin_edit.py`, `tests/test_twin_window_unit_js.py`, `tests/test_twin_opening_patch_js.py`.

**Task 5. Transom (Codex)**

- `transom` field with validation. Turning it on raises the head and refuses the edit when there's no room.
- Generator: transom bar, per-unit fixed lights, grille.
- Card rows and Argyle.
- Tests: the same files plus the bake geometry key.

**Task 6. Piece 2 landing (Claude)**

- Look check with a narrow, wide, narrow package with a transom.
- Counts, capabilities, version, review, final land.
