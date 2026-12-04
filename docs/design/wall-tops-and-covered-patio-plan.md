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
- Owner decision: a building with no drawn roof keeps the flat fallback
  (folded into the next fix round with a test).

## Task 5 (Codex): stairwell ceilings (own piece, after Tasks 1+4 land)

- Field `ceiling: 'flat'|'sloped'` on building stairs, default flat when
  absent: `services/twin_model_ops.py` (~1438-1466, add/update stair),
  `services/twin_plan.py` (~621 validation), Argyle tool text in
  `services/agent_tools_v2.py` (~8135), stair card `static/twin/editor/stair_shelf.js`
  / `selection_fields.js`.
- Geometry in `twin_generator.js` near `drawFlatCeiling` (stair cuts ~2816)
  and `twin_ceilings.js`: Flat = patch over the stair opening at the upper
  level's ceiling line (roof rule applies), minus upstairs room ceilings;
  Sloped = soffit from lower ceiling line at `from` to upper ceiling line at
  `to`, plus side and foot closing faces; both draw the floor cut's edge
  faces. Ceiling material, existing ceiling batches.
- Tests first: field validation (server + local ops), Flat patch height and
  coverage, Sloped soffit plane and constant headroom, no gaps along the
  shaft, batch count unchanged.
- Gate: flat ceilings, ceiling slots/card/field/pick tests, stair tests.

## Task 2 (Codex): porch beams and gable ends

- **Porch beam (generator, automatic).** For every porch whose `porch_beam` is
  not `false`: on each porch polygon edge with no house wall under it that lies
  under a roof edge (eave or rake, walled or supported roof), a beam 0.5 x 0.75
  ft, top at the porch flat ceiling line (`drawFlatCeiling` flatZ), post to
  post / wall to post, trim material, batched with trim. Rake and eave fascia
  extend down to the beam top so no gap is left. Reuse or retire the legacy
  `section.gable_beam` box (`twin_generator.js` ~2585) so one beam is drawn.
- **Beam switch.** `porch_beam: false` stored only; field on the porch card
  beside Flat ceiling (`static/twin/editor/cards.js` / `selection_fields.js`),
  server field handling as `flat_ceiling` (`services/twin_model_ops.py`
  ~1232, `twin_edit.py`), Argyle through the same field edit.
- **Gable ends.** Walled section field `gable_ends: {side: 'closed'|'pent'}`
  (sides x0/x1/y0/y1; `ends` already holds gable/clip/hip so it is not reused).
  Closed is valid only on a gable/clip side over an open porch side; pent on
  any walled gable/clip side. Validation in a shared helper in
  `static/twin/roof_box_contract.js` (`walledGableEndChoices(section, building)`)
  and on the server (`services/twin_model_roofs.py`, `twin_model_ops.py`);
  refuse elsewhere; Open removes the key. Card: Ends Open / Closed / Closed
  with roof across on the walled roof card (`roof_support_shelf.js` or the
  walled roof card, whichever shows roof edits).
- **Closed geometry.** Wall on the beam up to the roof underside, house wall
  thickness and siding, following the slope like a gable end, in the house
  outer wall plane when within 1 ft else on the porch edge; batched with
  siding; weather cover and bake treat it as wall.
- **Pent geometry.** Fills the rake overhang only: from the gable wall plane
  out to the rake fascia line, rake edge to rake edge, low edge on the main
  roof's eave line, main roof pitch and material, eave-matching fascia, drip
  edge, no gutter. Never past the rake fascia.
- Tests first: `tests/test_twin_porch_beams_js.py` (beam on open sides only,
  height, no fascia gap, switch off removes it, no double beam with
  gable_beam), `tests/test_twin_gable_ends_js.py` (closed wall plane and
  heights, pent extent flush with overhang on a porch gable and on a gable over
  a wall, refusals in the contract), `tests/test_twin_gable_ends_ops.py`
  (server validation, Open clears, porch_beam field).
- Gate: those three plus `test_twin_awning_box_js.py`,
  `test_twin_awning_box_ops.py`, `test_twin_awning_editor_js.py`,
  `test_twin_roof_ends.py`, `test_twin_model_roofs.py`,
  `test_twin_porch_posts_js.py`, `test_twin_flat_ceilings_js.py`,
  `test_twin_flat_ceiling_field.py`, `test_twin_roof_join_cost_js.py`,
  `test_twin_wall_tops_js.py`, `test_twin_roof_water_js.py`.

## Then (Claude)

After-captures on the owner's house (overview, front-bay, pool-house,
patio-join-outside/under, patio with both ends Closed), cost on High, version
bump, capabilities entry, final review, land.
