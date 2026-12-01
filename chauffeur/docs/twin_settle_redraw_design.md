# Editor redraw after an edit: model swaps and effect fixtures

Two owner-reported bugs, one cause.

- Changing the model on a door or window does not show until the editor reloads.
- Moving or redrawing an effect fixture (fountain, fire, laminar, mist...) does not show until reload.

## Cause

After every saved edit the editor calls `view.settle(plan)` (`static/twin/twin_view.js`).
Settle picks one of two paths:

- **rebuild**: `buildTwin` regenerates changed buildings (keyed, others reused) and builds the effects group.
- **deform**: `rebuildLevel` moves the existing vertex ranges of walls, rooms and hosted pieces in place. Fast, used for drags.

The rebuild test is incomplete:

1. Openings, items and anchors are deformed whenever their record changes. The deformer only knows
   position, host, wall slide and opening size. A new `model` (or an item's new `asset`) is a
   different mesh, so the deformer finds nothing to move and the old model stays.
2. `effect_fixtures` live at plan level. Settle compares only building records and materials, so an
   effect edit takes the deform path, and the effects group built at the last full rebuild stays.

The building key already includes opening models, so a rebuild would draw them correctly; the bug is
only that settle never asks for one.

## Fix

1. **Deformable fields are explicit.** Settle strips the fields the deformer handles
   (`at`, `wall`, `host`, `offset`, `position`, `width`, `sill`, `head`) from each opening, item and
   anchor and compares the rest. Any other difference (model, asset, kind, rotation, scale, mirror,
   swing, and anything added later) forces a rebuild. The building key reuses every other building,
   so only the edited building regenerates. Drags still take the deform path.
2. **Effects swap on their own.** `effects/index.js` gains `effectsKey(plan)`: the effect fixtures plus
   the plan parts `resolveFixture` snaps them to. The twin records the key it built with. On the deform
   path, a changed key disposes the old effects group and builds a new one in place, without a
   building rebuild. Cost: one effects group rebuild per committed edit, same draws and programs as
   before (same material types, so the program cache is reused).

Out of scope: drag previews of effects (the overlay already moves); viewer pages (they rebuild on load).

## Tests

- `tests/test_twin_view_settle_js.py`: model change on an opening takes the rebuild path and the new
  model's key is in the building key; item `asset` change rebuilds; a pure slide (`at`) still deforms;
  an effect fixture move on the deform path replaces the effects group and the old one is disposed;
  an unrelated edit keeps the same effects group.
- Browser check on the demo house: swap a window model and move a fountain, before and after shots.

## Split

One Codex job (test-first, settle and effects key), reviewed by Gemini. I do the browser check.
