# Plan: wall tops and covered patio

Design: `docs/design/wall-tops-and-covered-patio.md`. Codex implements both
tasks in order; Claude reviews each (Gemini is out until Dec 8).

## Task 1 (Codex): a wall stops at the lowest roof over it

- `chauffeur/static/twin/twin_generator.js`, wall `limits` (~1784): per face,
  take `lowestRoofAbove(storeyRoof.sections, x, y, l.elevation + 0.5)` instead
  of `heightAt(storeyRoof.sections, ...)`; keep the visible-envelope and slab
  caps. A wall under one roof is unchanged.
- Gable carry: where the wall behind a lower roof (the upper storey wall, or
  the existing gable fill for an unowned gable end) starts above that lower
  roof, it reaches down to it, so no strip opens over the bay roof.
- Tests first, new `tests/test_twin_wall_tops_js.py` (node fixture, like
  `test_twin_roof_joins_js.py`): two first-floor roofs over one wall, the wall
  takes the lower; single roof unchanged; no open strip between the bay roof
  and the wall/fill above; interior wall between two flat-ceiling rooms stops
  at the lower ceiling.
- Gate: `test_twin_wall_tops_js.py`, `test_twin_roof_joins_js.py`,
  `test_twin_roof_js.py`, `test_twin_flat_ceilings_js.py`,
  `test_twin_roof_join_cost_js.py`, `test_house_twin_wall_live.py`.

## Task 4 (Codex): flat ceilings stay under the roof

- Diagnose first on the owner export (offline Node build): every flat ceiling
  vertex above the visible roof underside over it, or outside every roof's
  plan coverage on a top floor, with its room, level and the code path that
  drew it (`flatCeilingPatches` fallback, support set from `roofUndersideFor`
  and its `plate > elevation + .5` storey filter, vertical vs square-to-slope
  thickness, envelope vs drawn/tucked roof).
- Fix in `chauffeur/static/twin/twin_generator.js` (`roofUndersideFor`,
  `drawFlatCeiling`) and `chauffeur/static/twin/twin_ceilings.js`
  (`flatCeilingPatches`). Roof undersides come from the tucked sections.
- Tests first: invented cases in `tests/test_twin_flat_ceilings_js.py` that
  fail today for each cause found (1.5-storey roof whose plate is at the
  upper floor, steep pitch, tucked roof), plus an owner-export check that
  skips when the export is absent.
- Gate: `test_twin_flat_ceilings_js.py`, `test_twin_ceiling_roof_slots_js.py`,
  `test_twin_flat_ceiling_card_js.py`, `test_twin_roof_join_cost_js.py`,
  `test_twin_roof_tuck_js.py`, `test_twin_wall_tops_js.py`.

## Task 2 (Codex): Closed end on a walled roof over an open porch side

- Contract `chauffeur/static/twin/roof_box_contract.js`: `allowedEndIndices`
  and `normalizeRoofBox` keep `ends[i] = 'closed'` for a walled roof on a
  gable/clip edge that lies over an open porch side (porch edge with no house
  wall under it). New exported helper `closableWalledEnds(roof, building)`.
- Server: `chauffeur/twin_model_ops.py` (ends update ~1654) and
  `chauffeur/twin_model_roofs.py` (~64) accept and validate the same rule;
  refuse on an eave or a walled side; Open removes the key. Argyle uses the
  same roof edit.
- Card: `chauffeur/static/twin/editor/roof_support_shelf.js` shows Ends
  Open/Closed for those walled roofs.
- Generator: beam 0.5 x 0.75 ft, top at the porch flat ceiling (`flatZ`
  ~2503), trim material, house wall to post; wall on the beam to the roof
  underside with the house wall's thickness and siding, following the slope;
  placed in the house outer wall plane when within 1 ft, else on the porch
  edge (`screenSpans` ~2646 is the span model). Batched with existing siding
  and trim. Weather cover and bake treat it as wall.
- Tests first: `tests/test_twin_closed_porch_ends_js.py` (geometry, plane,
  heights, refusals in the contract) and
  `tests/test_twin_closed_porch_ends_ops.py` (server validation, Open clears).
- Gate: those two plus `test_twin_awning_box_js.py`,
  `test_twin_awning_box_ops.py`, `test_twin_awning_editor_js.py`,
  `test_twin_roof_ends.py`, `test_twin_model_roofs.py`,
  `test_twin_porch_posts_js.py`, `test_twin_flat_ceilings_js.py`,
  `test_twin_roof_join_cost_js.py`.

## Then (Claude)

After-captures on the owner's house (overview, front-bay, pool-house,
patio-join-outside/under, patio with both ends Closed), cost on High, version
bump, capabilities entry, final review, land.
