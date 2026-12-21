# Bake key-mismatch: plan

Design: `bake-key-mismatch.md` (approved 2026-12-21). One piece.

## Task 1: tier-proof bake geometry (Codex)

- `chauffeur/static/twin/kitchen_run_geometry.js:46`: `high = tier === 'high' || tier === 'max'`.
  Audit every other `tier` branch reached by kitchen runs and built-ins
  (`built_in_parts.js`, `kitchen_run_*.js`, anything `buildKitchenRuns` calls) under the same rule.
- `chauffeur/static/twin/door_leaf.js`: every `tier === 'high'` branch also covers `'max'`.
- `chauffeur/static/twin/twin_generator.js:1140`: the clone shortcut
  (`cloneBakeGeometry`) is taken only when `tier` is `'high'` or `'max'`; Low and
  Medium take the neutral rebuild at `BAKE_SOURCE_TIER`.
- Any other generator tier branch (outside `twin_yard.js`, which already handles
  `bakeSource`) that changes bake-receiving geometry between High and Max: same rule.
- Test first: extend `chauffeur/tests/test_twin_bake_tier_key_js.py` fixture with a kitchen
  run (shaker fronts, glass upper, an appliance), a built-in and an interior door
  with a six-panel leaf. Assert the atlas key and mesh signature are equal for
  Low, Medium, High and Max on both the drawn (copy) and the neutral path. Must fail
  on main before the fix.

## Task 2: a mismatch that names its cause (Codex)

- `chauffeur/static/twin/bake/atlas.js` `buildAtlas`: return `parts` beside `key`, a short
  ordered list of `{id, label, key}` digests: authored plan, generator stamp, room
  data, then one per building, level and batch (label uses the building, level and
  batch names a person sees, e.g. "Kitchen cabinets on Ground"). The atlas `key` must
  stay byte-identical to today.
- Carry `parts` through the atlas worker/transport (`atlas_transport.js`) and `runtime.js`.
- `runtime.js:1244`: the key-mismatch error carries the runner's parts.
- `bake_runner.js`: the failed job reports `{error, key, parts}` to the server.
- Server job store: keep the runner's parts on the failed job (bounded size).
- Editor: on a failed key-mismatch job, compare with its own parts and show
  "Bake runner built <label> differently" next to the bake buttons; fall back to the
  current text when parts are missing.
- Tests: unit tests for the parts list (stable, key unchanged, one entry changes
  when one batch changes), runner payload, server storage, editor message.

## Task 3: check and ship (me)

- Live check on the demo appliance kitchen (`tools/demo_seed.py`
  `seed_kitchen_appliance_models`): editor key = runner key = viewer key at Low and Max.
  `chauffeur/tests/test_house_twin_bake_tier_key_live.py` extended if it fits.
- Cost: Max triangle delta on the demo kitchen; Low/Medium neutral rebuild ms.
- Before/after screenshots of Max cabinet fronts.
- `python chauffeur/tools/bump_version.py`, `system_capabilities.md` entry, commit.
- Review: one review of tasks 1 and 2 by a maker other than Codex.
