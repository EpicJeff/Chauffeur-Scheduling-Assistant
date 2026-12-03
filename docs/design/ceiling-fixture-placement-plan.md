# Lamp fixtures on ceilings: plan

Design: `ceiling-fixture-placement.md` (approved 2026-12-02).

## Task 1 (Gemini): reproduce, test, fix

- Reproduce in Chromium on demo houses (one storey with flat and vaulted
  ceilings, two storeys), editor light placement, at several camera angles;
  record where the lamp lands and which cause (design 1-4) produced it.
- Tests first, node JS in a new `chauffeur/tests/test_twin_ceiling_pick_js.py`
  (pattern: `twin_editor_dom.py` PRELUDE + a real `buildTwin` scene where
  feasible):
  - upward ray inside the lower room of a two-storey house resolves to that
    room's ceiling at the drawn height, never the upper room;
  - shallow upward rays from four directions either land inside the room on
    its ceiling or return no surface; never outside the room outline;
  - vaulted top-floor ceiling with the roof group hidden returns the drawn
    height, not the level's nominal ceiling.
- Fix in `chauffeur/static/twin/twin_view.js` (`pick`: rank near-tied room
  boxes by their exact drawn surfaces; drawn ceilings stay pickable when their
  roof group is hidden but the ceiling is shown) and
  `chauffeur/static/twin/editor/library.js` (`surfaceAt` room branch: slab
  from below = ceiling of the room beneath; plane point must lie inside the
  room polygon else null; `ceilingAt` unchanged in contract).
- `fixtures.js` `surface()`: a rejected ceiling click places nothing and the
  note says "Click a ceiling, wall or floor".
- Neighbour tests: test_twin_fixture_editor_js, test_twin_line_fixture_tool_js,
  test_twin_plain_selection_js, test_twin_yard_rooms_editor_js,
  test_twin_awning_box_js, test_twin_ceiling_roof_slots_js.

## Task 2 (Codex): independent review

## Task 3 (EM): browser check, before/after shots, capabilities note, bump, land
