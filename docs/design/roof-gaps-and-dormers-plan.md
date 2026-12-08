# Roof gaps, dormers and porch framing: plan

Design: docs/design/roof-gaps-and-dormers.md (approved 2026-12-08). Two pieces.

Owner export for tests: `TWIN_OWNER_EXPORT` (skip when absent), never
committed. Gate lists name test files one by one.

## Piece 1: Roofs meet cleanly

**Task 1 (Codex): seam probe + bay gap (rule 1).**
- Confirm the bay, patio and dormer causes on the owner export first, with
  numbers, in the report.
- New `tests/twin_seam_probe.mjs`: `seamGaps(out, building, opts)` builds
  rays along every roof edge within 1.5 ft of a wall, gable end or other
  roof. Each sample sits 0.05 ft above the roof's top surface and casts a
  horizontal ray toward the contact, up to 1.5 ft. A miss is a gap
  `{building, roof, against, at:[x,y,z]}`. Used by tasks 1 to 5.
- New `tests/test_twin_roof_seams_js.py`: fixtures for a bay hip under a
  gable end (the contact in the hip's overhang band), a shed on a wall, a
  dormer on a gable, and a patio shed over a gable eave. Owner export case.
  Write the tests first; they fail on the bay before the fix.
- Fix in `static/twin/twin_roof.js` `gableEnds(..., floor)`: the carry
  reaches the lower roof's actual top including the overhang band.

**Task 2 (Gemini): dormer clip (rule 2).**
- `roofSolids` / `mitrePlan` in `twin_roof.js`: a dormer and its parent
  are trimmed as two roofs, the dormer always the one trimmed; the parent
  stays closed. Covers skin, slab, soffit, fascia, gutters, gable ends and
  rain.
- Test: no dormer triangle more than 1e-3 ft below the parent's top
  (fixture + owner export); the seam probe stays clean on the dormer
  fixture.

**Task 3 (Codex): a covered roof stops at its cover (rule 3).**
- The lower roof ends at the higher roof's edge or wall line. No eave,
  soffit, fascia, gutter or rain underneath. The higher roof's closed edge
  carries down to the lower surface (rule 1).
- Test: patio fixture + owner pool house: nothing of the main roof inside
  the patio shed's plan area past its edge line, and the seam probe is clean.
  Bake stamp bump.

Then: cross review (Gemini reviews Codex, Codex reviews Gemini), captures
and look check, version bump + capabilities entry, land piece 1.

## Piece 2: Porch framing lines up

**Task 4 (Gemini): porch framing (rule 4).** `static/twin/porch_beams.js`
and the beam/end/soffit emit in `twin_generator.js`:
- beam centre on the post line;
- closed-end face flush with the beam's outer face;
- boxed soffit from the overhang back to that face;
- beams to the corner post, butt-joined;
- gutters on the fascia line.

Scoped patches stay equal to cold builds (`structure_patch.js`). Tests:
framing fixtures (gable porch, shed patio with closed ends, wrap porch)
plus the owner export, and the seam probe.

**Task 5 (Codex): review of task 4.** Fixes go to Gemini. Then captures,
bump and the final land.

Neighbour tests for gates: test_twin_roof_joins_js.py,
test_twin_roof_tuck_js.py, test_twin_wall_tops_js.py,
test_twin_roof_join_cost_js.py, test_twin_flat_ceilings_js.py,
test_twin_porch_beams_js.py, test_twin_roof_mitre_js.py.
