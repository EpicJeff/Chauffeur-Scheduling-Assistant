# Plan: viewer taps release the orbit

Design: `twin-tap-claims-release-orbit.md`. One task. Codex implements it test-first and Gemini reviews it.

## Task 1: claim taps with preventDefault (Codex)

Files:
- `static/twin/live/mow_zones.js`: in the canvas `pointerup`, return early when `e.defaultPrevented`; on a zone hit, call `e.preventDefault()` instead of `e.stopImmediatePropagation()`.
- `static/twin/live/mowers.js`: in the capture `pointerup`, return early when `e.defaultPrevented`; replace both `stopImmediatePropagation()` calls (the bearing-fix tap and the mower hit) with `preventDefault()`.
- `static/twin/live/cars.js`: in the capture `pointerup`, return early when `e.defaultPrevented`; replace `stopPropagation()` with `preventDefault()`.
- `static/twin/live/ring.js` `up()`: when `event.defaultPrevented` is set on entry, `cancel()` and return with no tap, open or scene call.

Tests to write first, in each file's existing harness:
- `tests/test_twin_mow_zones_js.py`: a zone tap reaches a document `pointerup` listener, selects the zone, and makes no scene tap.
- `tests/test_twin_mowers_js.py`: a mower tap reaches a document `pointerup` listener and opens the card.
- `tests/test_twin_cars_js.py`: a car tap reaches a document `pointerup` listener and opens the card.
- `tests/test_twin_ring_js.py`: a `pointerup` that is already defaultPrevented makes no scene tap and leaves no pointer pending.

Gate: those four files, plus `tests/test_twin_ring_edges_js.py`, `tests/test_twin_mow_zone_editor_js.py` and `tests/test_twin_modes_js.py`.
