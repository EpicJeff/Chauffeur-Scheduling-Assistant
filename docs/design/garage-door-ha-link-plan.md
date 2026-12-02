# Plan: garage doors link, open pose, rolling motion

Design: `garage-door-ha-link.md`. Contract: the stubs at the end of `chauffeur/static/twin/garage_door.js` (`garageLink`, `garageTarget`, `garageDriver`, `GARAGE_TRAVEL_S`).

## Task 1: Link on the door (Codex)

Files:
- `chauffeur/static/twin/object_schema.json`: opening field `entity`, `{"type":"ha_entity","kind":"garage","label":"Open/closed from","domains":["cover","binary_sensor"],"default":null}`.
- `chauffeur/services/twin_objects.py` `validate`: type `ha_entity`. Valid values are `None`, or a string matching `^(cover|binary_sensor)\.[a-z0-9_]+$` whose domain is in `spec['domains']`. An empty string is normalised to `None`.
- `chauffeur/services/ha_api.py` `get_entities`: add `device_class` from the attributes. This is additive.
- `chauffeur/main.py` `_house_stream_entities`: add `o['entity']` for every opening in every building, when the opening is a garage door, has an entity and is not a ghost. Add it only on the whole-house path (`area is None`), beside `light_entity`.
- `chauffeur/static/twin/garage_door.js`: implement `garageLink` and `garageTarget` per the contract. Keep `garageEntity` as a thin wrapper, or remove it once nothing calls it.
- `chauffeur/static/twin/live/modes.js`: each garage door records `garageLink(layout, view.plan, building, opening).entity`. `update()` uses `garageTarget(entity, states[entity]).open`, still through `garagePose(group, open)`. Task 2 replaces this with the driver.
- `chauffeur/static/twin/editor/object_shelf.js`: replace the old hint with a Home Assistant row. The rules are below.

Card rules:
- The `ha_entity` field is skipped in the generic loop and drawn as its own row.
- The input sits in a `<label>` "Open/closed from". It is a text input with a datalist through `linkEntityPicker(input, ['cover','binary_sensor'])`.
- Suggestion order: garage covers (`device_class` garage) first, then binary sensors of class garage_door, door or opening, then the rest.
- The input saves on change through the existing `set_object` op. An empty value saves `null`.
- A **Clear** button saves `null`. It is shown only when a value is set.
- Status line, `aria-live="polite"`. The `<name>` comes from the suggestion row, else the id. `<State>` is Open, Closed or Unavailable from the fetched row:
  - picked: `Follows <name> (picked here) · <State>`;
  - placed, found through the `devices` already passed in: `Follows <name> (placed on this door) · <State>`;
  - none: `Not linked. Pick a sensor, or drag a garage door device onto it.`;
  - HA away (fetch failed or empty): `Home Assistant is not connected.`, with the typed value kept.
- Read-only when `!canEdit()`, like the other fields.

Tests first:
- `chauffeur/tests/test_twin_garage_js.py`:
  - update `card_selects_and_single_ops_and_device_hint` to the new row (its old hint assertion goes);
  - add `garageLink` precedence: picked beats placed cover; placed cover; placed binary_sensor; placed non-garage device ignored; none;
  - add `garageTarget` mapping: cover open, opening, closing and closed; binary on and off; unavailable; missing;
  - add card pick, Clear, null-on-empty and the status lines.
- A Python test (new `chauffeur/tests/test_twin_garage_entity.py`):
  - `set_object` with `entity` on a garage opening accepts a cover and a binary sensor;
  - it refuses `light.x`, a malformed id, and any non-garage opening;
  - `_house_stream_entities` includes the picked id, with HA mocked as in its existing tests.

Gate: `test_twin_garage_js.py`, `test_twin_garage_entity.py`, and the existing tests of `_house_stream_entities` and `get_entities`, found by name.

## Task 2: Open pose and rolling motion (Gemini)

Files: `garage_door.js` (build and pose), `live/modes.js` (driver wiring), `twin_view.js` (one per-frame hook), the warm-up path that compiles the viewer scene, and `static_matrices.js` / bake exclusions (verify only).

Geometry and skinning:
- Each part becomes one `THREE.SkinnedMesh`, with one bone per section and a 4-wide `skinIndex`/`skinWeight` (weight 1 to the section's bone).
- Geometry is built per section in section-local space.
- The carriage strap and overlays are split at section joints so no box spans two bones.
- Closed equals the bind pose, so a closed door is identical to today: the existing `build:*` tests keep passing on bounds.

Track (feet, door group space; inward sign = `inward`):
- vertical leg from the sill to the head;
- a quarter arc of radius 1.25 ft (15 in);
- a horizontal leg back under the ceiling, at the head plus 1.25 ft, set back by `setback`.

Each section's bottom roller sits at arc length `s` and its top roller at `s + sectionHeight`. Both lie on the path, and the section's bone aligns between them. At travel `t`, the bottom roller of the lowest section sits at `s = t * height`.

When fully open:
- the bottom edge is at the header;
- the inside face points down (outside face up; a rigid roll cannot give both top-at-back and outside-down);
- the top section is furthest back.

The driver:
- `GARAGE_TRAVEL_S` = 12 for a full run; it reverses from where it is;
- `set(open, {animate:false})` on build, rebuild and stale;
- `step` is called from the render loop only while any door moves. Expose `view.frameSteps` (a Set of functions) in `twin_view.js` and call it before `render()`.

Wiring in `modes.js`:
- a cover reporting moving animates at once;
- the first state after build jumps;
- later changes animate;
- stale or off jumps closed, as today's line 411 does.

Warm-up: make sure the skinned programs (colour and shadow depth) compile in the existing viewer warm-up, so the first open does not stall.

Tests first, in `test_twin_garage_js.py`:
- closed equals the bind pose;
- in the open pose, the bottom edge is at the header, the outside normal points down, the top section is furthest back, and both sides of `inward` clear the wall;
- every roller lies on the track at `t` = 0, .25, .5, .75 and 1;
- sections do not overlap;
- reversing mid-travel continues from the current `t`;
- `animate:false` jumps;
- `step` returns false at rest.

The old `open_pose_is_inside_and_clears_wall_on_both_sides` becomes these tests.

Measure and show (Gemini drives Chromium on the demo house):
- draws and triangles, before and after, closed and open;
- program count after shaders settle, before and after;
- a clip of the door rolling open and shut, from outside and inside;
- before and after stills of the open pose.

## Task 3: Check, review, land (Claude, me)

- Reviews: Gemini reviews task 1 and Codex reviews task 2.
- I take the browser look in the default overview, the garage focus and a close-up.
- I write the `system_capabilities.md` entry, bump the version, then do the final review and land.
