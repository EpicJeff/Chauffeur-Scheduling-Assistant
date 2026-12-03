# Every room has a flat ceiling (toggle off for vaulted)

## What the owner gets
Every room and porch draws a flat ceiling at its level's ceiling height, mirroring its floor outline, without picking a material first. A **Flat ceiling** switch on the room card (on by default) turns it off for a vaulted room, which then opens to the roof or the floor above, as today.

## Rules
- **Height:** level elevation + `level.ceiling`. A sunken or raised room (`floor_offset_ft`) keeps the level's ceiling line.
- **Outline:** the room polygon, minus stair holes, the same way the floor is cut.
- **Roof dips below it:** where the roof underside (or a slab above) comes lower than the flat ceiling, the flat part stops there. Over that strip the room's ceiling finish follows the roof slope down, like the knee walls in a finished attic room.- **Finish:** `ceiling_material` if set (room, then level, then building, then house), otherwise the kit's plain default ceiling look. Existing choices carry over unchanged.
- **Switch off (vaulted):** today's behaviour, unchanged. The ceiling follows the undersides of the roof and the floor above, in the room's ceiling finish if one is set; with no finish set, the bare roof underside and slab show.
- **Undersides always draw**, as now; a room takes them as its ceiling only when its switch is off.
- **Porches:** included, switch on by default. A porch's flat ceiling sits at the lower of the level's ceiling line and the lowest point of the roof underside over the porch (normally the porch roof's plate, where the beam would be), so a sloped porch roof still gets a fully flat ceiling under it. Finish: the porch's `ceiling_material` if set, otherwise the porch ceiling finish (beadboard by default). Every porch gets it, whether or not it has a room record. The switch shows on the porch card. Off gives today's porch look: the roof underside.

## Views
- The single-floor view cuts the ceiling away, as it does now.
- A top-floor ceiling hides with the roof when the roof is faded or hidden in the outside view, so looking in from above still works. A ceiling under an upper floor hides with that floor. This is the same domain rule ceilings use now.
- Ceiling picking (lamps, models) lands on the flat ceiling. Ceiling-hosted lamps already sit at `level.ceiling`, so placed lamps meet the new surface without moving.

## Data and the hand path
- Room and porch-record field `flat_ceiling`: absent or `true` means on; it is stored only as `false`. Validated and cleaned in `twin_plan.py` / `twin_model.py`, editable through `twin_edit.EDITABLE['room']` and `['porch']`. A matching room owns the switch; a porch without one uses its porch record.
- Room card: a **Flat ceiling** checkbox beside Floor height, the same control as a wall's Exterior.
- Argyle: the same field through `house_design` `set` edits on rooms and porch records, listed in the tool text. Hand and agent paths match.

## Cost
- Ceilings batch per parent group and material (plan Task 4), with shared material programs, no shader change and no new samplers. Owner house: ceiling draws 57 -> 8, total draws +8 (85 -> 93), triangles +999 (94,274 -> 95,273).
- **Bake:** room ceilings now exist in every house, so the geometry key changes. **One rebake** per house after this lands.

## Tests
- Generator (Node harness): default flat ceiling at the right height and outline with no material set; `ceiling_material` carries over; switch off gives today's patches exactly; a gable top-floor room gets flat in the middle and roof-following strips at the sides, with no overlap and no gap; a stair hole is cut; a porch under a shed roof gets one flat ceiling at the plate in the porch ceiling finish, and off gives today's underside; a sunken room keeps the level's ceiling line.
- Views: single-floor cutaway hides the ceiling; roof fade hides top-floor ceilings; ceiling pick lands on the flat ceiling (extend `test_twin_ceiling_pick_js.py`).
- Python: field validation, edit, save round trip, agent edit.
- Card: the switch shows on rooms and porches, and saves.

Out of scope: per-room heights, tray ceilings, attic rooms.
