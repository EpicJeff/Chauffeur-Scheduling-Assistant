# Room flat ceilings: plan

Design: `docs/design/room-flat-ceilings.md` (approved 2026-12-03).

## Contract
- Room record field `flat_ceiling`. Absent or `true` = flat ceiling on. Stored only as `false`; setting it back to `true` removes the key.
- Porches are rooms with `kind: 'porch'` in the model, so a porch's switch is its room's field. The porch card (piece kind `porch`, same id as its room) edits the room with that id.
- JS helper `flatCeilingOn(room)` in `static/twin/twin_ceilings.js`: `room?.flat_ceiling !== false`.

## Task 1: field, edit path, card, Argyle (Codex)
- `services/twin_edit.py`: add `flat_ceiling` to `EDITABLE['room']`; boolean check like wall `exterior`; `true` pops the key.
- `services/twin_model_ops.py`: the `set` op accepts it through `_set_field`; porch rooms too.
- `services/twin_plan.py`: room cleanup drops a non-boolean `flat_ceiling` with a note; `true` is dropped (default).
- `services/agent_tools_v2.py`: field list near the room edit (~10260) and tool text name `flat_ceiling` (on/off).
- `static/twin/editor/cards.js`: `fields.room` gets `flat_ceiling` as a checkbox (same control as `exterior`), label "Flat ceiling", checked when not `false`; shown on rooms, porch rooms and the porch card; saves through the same edit path; `static/twin/editor/selection_fields.js` and `local_ops.js` if they mirror room fields.
- Tests first: twin_edit set/clear/validate; model op `set` on a room and a porch room with undo; plan cleanup; agent edit; card JS (checkbox shows on room and porch, saves `false`, unchecking then checking removes the key).

## Task 2: geometry and views (Gemini)
- `static/twin/twin_generator.js` (~2150-2221) and `static/twin/twin_ceilings.js`:
  - Rooms with `flatCeilingOn` get a flat ceiling at `level.elevation + level.ceiling` over the room polygon minus stair holes. Porches use min(level ceiling line, lowest roof underside over the porch polygon).
  - Where a support (slab bottom above, or roof underside) is lower than the flat plane, the flat part is removed and the room's ceiling follows that support's underside there (today's patch). No overlap, no gap.
  - Domain grouping as today: the part under an upper floor goes in that floor's group, the part under the roof goes in the roof group.
  - Finish: `kindMat('ceiling', room)` for rooms, the porch ceiling role for porches, with `ceiling_material` winning. Drawn with no slot set (drop the `hasCeilings` gate for flat ceilings). Tagged `part: 'ceiling'`, room piece id, same as today.
  - `flat_ceiling: false`: exactly today's path.
- Views and pick (`static/twin/twin_view.js`): the single-floor cutaway hides the ceiling; a top-floor ceiling hides with the roof; ceiling picks land on the flat ceiling.
- Tests first: update `tests/test_twin_ceiling_roof_slots_js.py` (no longer "no ceiling when unset") and add flat-ceiling cases; extend `tests/test_twin_ceiling_pick_js.py`; porch shed-roof case.

## Task 4: ceiling draw batching (Codex)
Measured on the owner's exported house: default ceilings add 57 draws (85 to 142) for 999 triangles. Ceilings are kept out of `mergeStatic` since v2.499.882, so every patch is its own draw. They fall into 8 groups by parent and material.
- Batch ceiling meshes that share a parent group and material into one draw, keeping the parent so cutaway and roof fade still work per domain. Keep per-room ownership through `snapRanges` (piece id, `part: 'ceiling'`), so picking, lamp placement, hover/selection, piece hiding, bake capture and the weather-open capture still see each room's ceiling.
- First find and keep whatever the v2.499.882 exclusion protects (material reuse refresh, ceiling flag on reused materials).
- Target on the owner's house: ceiling draws at most 8; triangles unchanged.
- `tests/test_twin_untouched_house_js.py`: the fixture opts its rooms and porch out (`flat_ceiling: false`) so it still guards everything else byte for byte against main.

## Landing (EM)
Screenshots of the owner's usual views (overview, building focus, room close-up, porch) on demo data; draws and triangles before/after on the owner's exported house; capabilities entry; version bump; final review; land.
