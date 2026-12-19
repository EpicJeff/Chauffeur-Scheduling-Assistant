# Turned end pantry, upper fillers, island end cabinets and hutch (piece 3 of the r2 reopen)

Owner asks, 2026-12-18:

- Their kitchen has a pantry at the end of a run that faces sideways to use a narrow space along the wall.
- A filler under the counter gets a full upper cabinet above it (a 3 in upper cabinet), and there is no way to put a matching filler strip up there instead.
- The 6 in maximum on a filler has no good reason behind it.
- A turned pantry must be allowed narrower than today's 12 in pantry minimum.

The owner's other configuration, a cabinet standing on the counter, is the `hutch` upper. The owner then found it wrong; section 5 redoes it.

## What the owner can do once it lands

- Turn the first or last pantry in a run to face out past the run end, sized to a narrow gap.
- Put a matching filler strip in the uppers above a base filler.
- Make a filler any width the wall allows.
- Put an island's end cabinets behind the front run without lengthening the island.
- Put a hutch under any cabinet, glass or stacked upper: the upper stays as it is and counter cabinets fill down to the counter.

## 1. Turned end pantry

**Record.** A pantry element takes `faces: 'front' | 'end'`. The default is `front`, and the key is omitted when it is front. Mirror the field in `twin_runs.py` and `kitchen_runs.js`.

**Where it is allowed.** Only on the first or last element of a kitchen wall run. Islands, built-ins and baths refuse it. The refusals are:

- "Only the first or last element can face the end."
- "A turned pantry can't share a corner; turn the corner off or face it front."
- "Only a pantry can face the end."

**Size.**

- `width_in` stays the size along the wall; for a turned pantry, that is its depth.
- The pantry range becomes 6 to 36 in, whichever way it faces. Narrow pull-out pantries are real either way.
- Out from the wall, it spans the run's base depth plus `forward_in`, the same as a front pantry.
- Its height is unchanged: the tall height, plus a stacked topper if one is set.

**Geometry** (`kitchen_run_geometry.js`):

- The body box is the same as a front pantry's.
- The door goes on the end face (the face pointing out of the run), not the front.
  - It is one door the full run depth, minus the usual reveals; when the face is over 21 in it is a pair, on both the body and a stacked topper (v2.499.1178).
  - It is hinged at the wall side, with the pull near the room side.
  - High gets shaker rails and a pull; Low gets a flat panel and no pull, following the existing tier rules.
- The front face (toward the room) becomes a finished end panel in the door material. The back end touches the next element, as before.
- A stacked topper on a turned pantry turns with it: its door goes on the end face too.
- The counter, backsplash and crown stop at its side as they do for a front pantry.

**Cost.** Same box count as a front pantry. The door and panel only swap faces, so there are no extra draws, and triangles are within a few dozen per turned pantry.

**Bake.** Add the marker `+run-end-turn-1` to the geometry key only when a turned pantry exists, so no other house rebakes.

**Editor** (`run_shelf.js`):

- A **Faces: Front / End** select appears only on a pantry that is first or last in a wall run.
- Changing an element's type or position away from that clears `faces`.

**Argyle:** the run element text gains `faces=front|end` (pantry, first or last element only).

## 2. Upper fillers

**Record.** A new kitchen upper type `filler`, labelled **Filler**. It is offered only on filler elements, and it becomes the filler's default upper (in place of `cabinet`).

The uppers offered on a filler become Filler / None / Cabinet / Glass / Shelf / Stacked to ceiling. The other upper types stay as they are, since a wider filler may want one.

**Geometry:**

- A face strip in the upper door material at the uppers' front plane.
  - It runs from the upper bottom to the upper top.
  - If either neighbour is stacked, it runs to the ceiling, like the hutch rule.
- A 3/4 in return goes back to the wall on any side that has no upper neighbour, so the strip never shows its edge.
- It takes the base filler's variant: `fluted` draws flutes at High and a flat panel at Low, the same as the base filler.
- Crown runs across it when the uppers have crown.

**Existing houses.** Records that omit a filler's upper change from a narrow cabinet to a filler strip on next load. That is the fix the owner asked for, so it rebakes those houses, under the marker `+run-filler-upper-1` (present only when a filler with an implicit or explicit `filler` upper exists). Records that set `upper.type:'cabinet'` explicitly keep their cabinet.

## 3. Filler width

The kitchen, built-in and bath filler ranges change from 1 to 6 in to 1 to 96 in. The 96 in maximum is only a sanity value for typing. The run's fit check still flags a run that overflows its wall.

## 4. Island end cabinets sit behind the front run

Owner, later on 2026-12-18: an island's `cabinet` or `shelves` end should not add length to the island. It belongs only on the back side.

**Today.** `ends.<side>` storage spans the whole island depth, from the counter front to the counter back, outside the box. `endOverhang` adds `depth_in` plus the overhang to the counter, so the island grows by the end depth.

**New.**

- A storage end sits inside the island's length.
- It occupies the zone behind the front run:
  - Across the island (z), it runs from the back of the front run (`bd` plus the back panel) to the counter's back edge (`hiZ`).
  - Along the island (x), it runs inward from the box end by `ends.depth_in` (9 to 18 in, default 12), tucked behind the front run's end element.
- It still faces out of the island end, using the same rotated storage builder and bay split as today, just over the shorter length.
- `endOverhang` for storage ends becomes the plain counter overhang, so the counter and the footprint no longer grow.
- The back panel and seating overhang between the two end cabinets are unchanged.

**Too shallow.** If the zone behind the front run is under 9 in deep (`faces:'both'`, or no back overhang), the end draws as a plain panel. The run fit shows "No room behind the front run for the {side} end cabinet; it needs 9 in of counter overhang." Records stay valid, and nothing is refused on load.

**Cost.** The same or fewer boxes than today, because the length is shorter.

**Bake.** Add the marker `+island-end-behind-1` to the geometry key only when an island has a storage end.

**Argyle and editor.** Reword the end help to say the cabinet sits behind the front run, at the end of the counter. The controls do not change.

**Tests.**

- Geometry, at High and Low:
  - the storage end lies inside x 0 to `depth_in` and z from `bd` to `hiZ`;
  - the counter `loX`/`hiX` equal the plain overhang;
  - the doors face out of the end;
  - the shallow case draws a panel and shows the fit message.
- The demo `twin-kitchen-island-ends`, if it exists, otherwise one added to `twin-kitchen-end-pantry`, captured at High and Low.

### 4a. Correction (owner, 2026-12-18 evening): the end cabinet spans the whole back side

The owner: the end cabinet should span the whole side of the back and squeeze the rear-facing cabinets in. The only change from the old behaviour was supposed to be that it no longer reaches the front.

- Across the island (z), a storage end runs from the back of the front run (`bd` plus the back panel) to the back face of the island:
  - `faces:'front'`: to the counter's back edge `hiZ` (unchanged from section 4).
  - `faces:'both'`: to the counter's back edge `hiZ`, overhang included (owner correction 2026-12-18: the overhang beyond the rear cabinets is filled by the end cabinet).
- The rear-facing row is squeezed: it fills the box length minus `ends.depth_in` at each storage end.
  - Even layout: the bays are recomputed over the shorter span.
  - Custom `back.elements`: widths are the owner's numbers and are not rescaled; the back-row fit check compares their sum with the shorter span ("Back row runs/is N in past/short of the space between the end cabinets.").
- The "too shallow" panel and its message apply to both faces when the zone from the front run's back (plus its back panel on `faces:'front'`) to `hiZ` is under 9 in deep.
- Bake: marker `+island-end-behind-3` replaces `-2`.

## 5. Hutch = a normal upper plus counter cabinets

Owner, 2026-12-18: the Hutch option isn't right. It should be exactly a normal upper (with the stacked option), with another set of cabinets filling the space between the uppers and the counter.

**Today.** `upper.type:'hutch'` (Base only) draws one 15 in deep box from the counter top to the upper top (to the ceiling beside a stacked neighbour). It has no stacked tiers or glass options, and its depth does not line up with the uppers beside it.

**New record.** The hutch becomes a flag on the upper, not its own type: `upper.hutch: true`.

- Allowed on a kitchen wall run's `base` element whose upper type is `cabinet`, `glass` or `stacked`. Refusals: "A hutch stands on a base cabinet." (other element types, islands, built-ins, baths) and "A hutch goes under a cabinet, glass or stacked upper." (other upper types).
- The key is omitted when false. Both mirrors (`twin_runs.py`, `kitchen_runs.js`).
- **Old records:** `type:'hutch'` still loads and is accepted on input (Argyle, old saves) and normalizes to `{type:'cabinet', hutch:true}`; when a neighbour's upper is `stacked` it normalizes to `{type:'stacked', hutch:true}`, keeping the old "to the ceiling" look. `hutch` leaves the upper type lists.

**Geometry** (`kitchen_run_geometry.js`):

- The upper draws exactly as it does without the flag: cabinet, glass, or stacked tiers with its `glass` doors option, crown as usual, same depth, bottom and top.
- Below it, a counter cabinet fills from the counter top to the upper bottom, flush with the upper's front (upper depth, 12 in by default), on the counter.
  - Doors in the run's door style; a glass run style gives shaker, as on the stacked lower tier rule. One door pair split at the usual 21 in rule.
  - No crown on the counter cabinet; the upper's bottom rail meets its top with no gap.
  - Under 6 in of space (a low upper bottom) draws nothing for the counter part.
- `upperBottom` for a hutch is the normal upper bottom again (no longer the counter top). The backsplash still stops at the counter behind a hutch, and a chimney hood's canopy side still starts at the counter beside one.
- Windows cut it as they cut uppers.

**Cost.** One more cabinet box set per hutch element (in existing slots: no new draws). Triangles about the same as one upper cabinet.

**Bake.** Marker `+hutch-upper-1` in the geometry key only when a hutch exists. Existing hutches change on next load; that is the fix.

**Editor** (`run_shelf.js`): "Hutch" leaves the upper list. A **Hutch: Off / On** select appears on a Base element whose upper is cabinet, glass or stacked. Changing the element type or the upper to another type clears it.

**Argyle:** the upper text drops `hutch` as a type and gains `hutch=true` (base, under cabinet/glass/stacked).

**Tests.**

- Contract: flag allowed/refused cases; old `type:'hutch'` normalizes to cabinet+flag and to stacked+flag beside a stacked neighbour, in both mirrors.
- Geometry (High and Low): hutch under cabinet = the plain cabinet upper's boxes plus a counter cabinet from 36 in to the upper bottom at the upper depth; hutch under stacked keeps both tiers to the ceiling plus the counter cabinet; glass options apply to the upper part only; backsplash stops at the counter.
- Editor: Hutch select shows only on Base with cabinet/glass/stacked, cleared on type change.
- Demo `twin-kitchen-end-pantry` gains a stacked hutch on a base, captured at High and Low.

## Pieces

This is one piece: **"End pantry, fillers, island ends and hutch"**. It lands after piece 2 (run slot models), and the owner can use every change the day it lands.

## Tests

- Contract (`test_twin_runs_contract.py`): `faces` validation and refusals; the pantry minimum is 6; the filler upper is the default and its uppers list; filler maximum 96.
- Ops (`test_twin_runs_ops.py`): Argyle text and the round trip.
- Geometry (`test_twin_run_geometry_js.py`), at High and Low:
  - the turned pantry has its door on the end face and a finished front panel;
  - the stacked topper turns with it;
  - the filler upper strip spans the upper bottom to the top, or to the ceiling beside stacked;
  - returns appear on open sides;
  - fluted is used at High and flat at Low.
- Editor (`test_twin_runs_editor_js.py`): the Faces select shows only on a first or last pantry; type and move clear it; Filler is the default upper.
- Parity corpus: unchanged for houses without either feature.
- Demo `twin-kitchen-end-pantry`: a run with a turned 9 in pantry at its end, and a 3 in fluted filler with a filler upper between uppers. It is captured at High and Low.
