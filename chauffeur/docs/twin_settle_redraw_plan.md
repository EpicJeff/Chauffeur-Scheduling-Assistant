# Plan: editor redraw after model swaps and effect edits

Design: `docs/twin_settle_redraw_design.md` (approved 2026-12-01).

## Task 1 (Codex): settle rebuild rule and effects swap

Files:
- `static/twin/twin_view.js`, `settle()`: before the per-level compare, strip the deformable fields
  `['at','wall','host','offset','position','width','sill','head']` from each opening, item and anchor
  of `before` and `after` and compare the rest per id. Any difference sets `rebuild = true`.
  `copyPartMaterials` becomes redundant under this rule; keep or fold it, behaviour must not change.
- `static/twin/effects/index.js`: export `effectsKey(plan)`, a JSON string of `plan.effect_fixtures`
  plus exactly the plan parts `resolveFixture` reads (read it; do not guess).
- `static/twin/twin_generator.js` `buildTwin`: store `next.effectsKey = effectsKey(plan)`.
- `static/twin/twin_view.js`, settle deform path: if `effectsKey(nextPlan) !== twin.effectsKey`,
  remove and dispose the old `twin.effects.group`, call `buildEffects(nextPlan, {tier, editor: !viewing})`
  (same arguments `buildTwin` uses), add its group to `twin.root`, set `twin.effects` and
  `twin.effectsKey`. Handle `null` both ways (first effect added, last effect removed).
  Anything that registers effects elsewhere (warm-up, live modes, bake exclusion via
  `userData.effectFixtures`) must see the new group; check `twin.effects` readers.

Tests first, in `tests/test_twin_view_settle_js.py` (Node rig, no browser):
1. Opening `model` change: settle returns `path: 'rebuild'` and the building regenerates once.
2. Item `asset` change: rebuild.
3. Opening slide (`at` only): still `path: 'deform'`, zero generations.
4. Effect fixture move with no building change: deform path, new effects group in the scene,
   the old group detached and disposed, zero building generations.
5. Edit that leaves effects alone (a wall slide): the same effects group object is kept.
6. Adding the first effect and removing the last effect both work on the deform path.

Gate: `python tests/test_twin_view_settle_js.py`, `python tests/test_twin_building_reuse_js.py`,
`python tests/test_twin_effect_editor_js.py`, `python tests/test_twin_edit_fast_live.py`.

## Task 2 (Claude): browser check

Demo house in the editor: swap a window model and move a fountain; before/after shots of the
default overview and a close-up. Report the effects swap cost (draws, programs) after settle.
