# Porch options: plan

Design: `docs/design/porch-options.md` (approved 2026-12-08). Build 4dbccf.

## Piece 1: Sides

**Task 1. Contract (Claude, done).**
- `static/twin/porch_sides.js`: `PORCH_SIDES`, `porchSides(porch)`, `skipEdge`,
  `skipPoint`, `sideGaps`, `sideRuns(building, room, porch)` -> `[{edge, side, from, to}]`.
- `services/twin_porch_sides.py`: the same plus `record_error(value)` (canonical
  stored form) and `with_sides(porch, value)` (drops legacy `screened`).
- `tests/test_twin_porch_sides_contract.py`: Python cases, JS = Python on every case.

**Task 2. Sides geometry (Gemini).** `twin_generator.js` porch block: replace the
`screenSpans` sheets with sides geometry built from `sideRuns`, split at posts on the
run, mullions over 6 ft, plate / mid rail / top rail / screen / lower. The top rail
meets the porch beam bottom recorded in the porch-edge loop, else `topAt`. Lower
via `buildRailing`, a knee `panelPrism`, or screen. Material slots frame (default
column kind), screen (built-in), lower (stair rail default), knee (siding).
Part `porch_sides` picks the porch. `structure_patch.js` scope key `sides`.
`postGeometry.screenKey` follows. New `tests/test_twin_porch_sides_geometry_js.py`.
Chromium shots: default overview, porch focus, close-up for screened/pickets,
screened/knee wall, railing.

**Task 3. Ops, card, Argyle (Codex).** `update_porch_sides` op in
`twin_porch_sides.py` (`apply_op`, `normalize` on plan load) wired like the stair ops
(`twin_model_ops.py`, `twin_model.py`, undo, Argyle ops list and house tool text, edit
field labels). Porch card **Sides** section (type, rail height, lower, slot rows);
side card toggle writes/removes a skip point. `library.js` porch lines use
`porchSides`. Scene parity: `update_porch_sides` proven. Demo shot
`twin-porch-screened` with demo seed data. Tests: `test_twin_porch_sides_ops.py`,
`test_twin_porch_sides_editor_js.py`, extended edit-parity and structure-patch cases.

**Task 4. Piece 1 review, look check, land.** Independent review, my own Chrome check
(before/after shots), capabilities entry, bump, `land --piece "Screened and railed
porch sides"`. Merge `main` after build 0a6258 lands its porch framing and recheck
the top rail.

## Piece 2: Porch doors

**Task 5. Doors contract, ops and card (Codex).** `porch_doors.js` /
`services/twin_porch_doors.py` (stairs pattern), `sideGaps` gains doors, ops
add/update/delete, side card Add door, handles, Scene rows, stair/door centring.

**Task 6. Door geometry (Gemini).** Screen door leaf and frame, gate leaf, model leaf
fitted like opening models; shots.

**Task 7. Piece 2 review, look, land.**

## Piece 3: Fireplace

**Task 8. Fire anchors on models (Codex).** Anchor kind `effect` with `effect: 'fire'`
and optional `to`; validation, anchor editor **Add fire point**, world transform helper.

**Task 9. Fireplace contract, ops and card (Codex).** `porch_fireplaces.js` /
`services/twin_porch_fireplaces.py`, `sideGaps` gains fireplaces, ops, card with fire
switch picker and Fire on toggle, Scene rows.

**Task 10. Fireplace geometry and fire (Gemini).** Inset/bump-out body, surround and
upper split, firebox recess, mantel, hearth, model firebox, fire effect at anchors
driven by switch or toggle; shots.

**Task 11. Piece 3 review, look, final land.**

## Makers

Codex: ops, validation, cards, Argyle, tests. Gemini: generator geometry and the
look, with its own Chromium checks. Claude (me): contracts, reviews of Gemini work
go to Codex and vice versa, look checks, landing.
