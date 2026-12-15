# Plan: robot cleaners, rooms from the map and a dock per floor

Design: `robot-cleaner-maps.md`. Split: Codex implements, Gemini reviews, Claude (EM) checks looks.

## Task 1 (Codex): Piece 1, rooms from the map
- `main.py` `_twin_cleaner_rooms`: when HA is available, the robot is linked and its
  `area_mapping` exists (adapter `clean_support(...)['areas']` is not None), served rooms are
  every non-ghost twin room in any building whose resolved `ha_area` is in the mapping.
  Otherwise today's rule (`twin_objects.cleaner_rooms`: dock's floor). Rooms on the dock's
  floor that are not served come back as `unmapped: [{building, room, name, why}]`
  (`why`: "Link this room to a Home Assistant area." or "Not on this robot's map. Map it in Home Assistant.").
  The clean endpoint keeps using the same served set.
- `twin_objects.cleaner_rooms`: drop `skip_rooms`; keep the dock-floor rule as the fallback.
- `object_schema.json`: remove `skip_rooms` from `robot_vacuum` and `robot_mop`; relabel
  `dock` "Home dock". Field order: Linked HA robot, Home dock, then the rest.
- Stored `skip_rooms` on existing robots is dropped on load and on save (no validation error).
  Remove its handling in `twin_objects.clear_deleted_docks`, `twin_fixtures.py:832`.
- `static/twin/live/cleaners.js`: offline fallback list (line ~61) and `row.rooms` (line ~105)
  stop reading `skip_rooms`; the floor tint uses the served rooms from the rooms endpoint
  that are on the robot's level, offline the dock floor. The robot card lists `unmapped`
  as one hint line under the rooms.
- Tests first: `tests/test_twin_cleaner_api.py` (mapped rooms across floors, fallback without
  mapping, unmapped hints, clean refuses an unmapped room), `tests/test_twin_cleaner_objects.py`
  (skip_rooms dropped on load/save), `tests/test_twin_cleaner_editor_js.py` (card order, no room list).
- `tools/demo_seed.py`: drop skip_rooms; the demo robot's HA fake gets an `area_mapping`.

## Task 2 (EM): Piece 1 review (Gemini), look check, capabilities, version, land

## Task 3 (Codex): Piece 2, a dock per floor
- Dock `robot` object ref; per-dock `map_anchor`, `map_rotation_deg`, `map_mirror`; migration from robot.
- Dock map derivation from segment ids (Roomba+ pmap) or floor (generic).
- Floor resolution: current_room area, newest region_last_cleaned pmap, map-tagged fixes,
  last known floor (stored), Home dock. **It's on** pick on the robot card.
- Robot, path and tint draw on the resolved floor; Pin/Fix/Flip act on that floor's dock.
- Brief written after piece 1 lands, with the install check results.

## Task 4 (EM): Piece 2 review, look check, land
