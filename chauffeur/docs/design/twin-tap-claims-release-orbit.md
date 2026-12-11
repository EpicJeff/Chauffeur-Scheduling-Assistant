# Viewer taps release the orbit (bug fix)

## The bug

In the twin viewer's Mowing mode, tapping a mowing zone selects it, but the camera then keeps orbiting with every mouse move until the next click, and that next click clears the selection.

## Cause

`OrbitControls` (r187) starts its drag on the canvas `pointerdown` and ends it on a `pointerup` listener on the **document**, in the bubble phase. The zone tap handler in `live/mow_zones.js` calls `stopImmediatePropagation()` on the canvas `pointerup`. That keeps the ring's scene tap from also firing, but it also stops the event from bubbling to the document, so the controls never get the release and stay in rotate.

Two other viewer taps have the same flaw. They use the same pattern, so they can leave the orbit stuck in the same way:
- `live/mowers.js`: tapping a mower, and the bearing-fix tap (capture phase, `stopImmediatePropagation`).
- `live/cars.js`: tapping a car (capture phase, `stopPropagation`).

## Fix

A tap that a viewer layer handles is **claimed** with `event.preventDefault()` rather than by stopping propagation. The event still reaches the document, so the controls always release.

- `mow_zones.js`, `mowers.js`, `cars.js`: replace the propagation stops on `pointerup` with `preventDefault()`, and each one returns early when `event.defaultPrevented` is already set, so the first layer that claims a tap still wins. The order stays as it is now: mower and car capture first, then zones, then the ring.
- `ring.js` `up()`: when the event is already claimed, end the pointer without a scene tap. This is the job the propagation stop used to do.
- On `pointerup`, `preventDefault()` does not cancel the click that follows, and the controls ignore it, so nothing else changes. The editor is not touched.

## Tests (written first)

- `test_twin_mow_zones_js.py`: a zone tap dispatched on the fake canvas reaches a document `pointerup` listener (the stand-in for the controls' release), selects the zone, and does not trigger the ring's scene tap. A plain drag still selects nothing.
- `test_twin_mowers_js.py` and `test_twin_cars_js.py`: a mower or car tap reaches the document `pointerup`, and opens its card without a scene tap.
- `test_twin_ring_js.py`: a claimed `pointerup` makes no scene tap and leaves no pointer pending.

## Check

In a browser on demo data, in Mowing mode: tap a zone, move the mouse with no button held, and the camera stays still while the zone stays selected. Tap a mower and a car the same way. Drag-orbit and the scene tap in All mode behave as before.

## Cost

No rendering change: no draws, shaders or textures. One cheap flag check per tap.

One piece only.
