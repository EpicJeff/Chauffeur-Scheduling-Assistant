# House Twin: turning a mode off keeps its devices

## The bug

The mode strip at the top of the House Twin (Lights, Climate, Energy, Security, All)
also filters the device markers. Each mode claims a set of device kinds
(`foreground` in `static/twin/live/modes.js`, `climate.js`, `energy.js`,
`security.js`), and `live.js` draws a marker only when a mode that claims it is on
(`modeForeground`, `live.js:444`). Turn Lights off and every light marker goes, so
those lights cannot be tapped or controlled from the twin. Only markers that need
attention survive.

## The fix

Modes control visualizations only. A marker's visibility depends on navigation
(floor, room, level shown) and level of detail, never on which modes are on.

- `live.js` `draw()`: drop the mode filter, so `shown` is every row that passes the
  navigation or level check.
- Unchanged: what each mode draws (real lights and washes, climate tints and labels,
  energy ribbons and labels, security emphasis and camera cones), the mode key, the
  saved mode set, solo (hold / Shift), All, clustering and labels.
- `modeForeground` and the per-mode `foreground` rules have no other caller after
  this. Remove `modeForeground`; keep each mode's `foreground` rule in place, since
  the security emphasis reuses its rule (`securityItem`).
- Solo mode also stops hiding other devices. Solo means "show only this
  visualization", which matches the owner's rule.

## Cost

No change in draws, triangles, shaders or textures. With fewer modes on, more
marker sprites can now be visible: the same count All already shows today, still
under the existing clustering and level-of-detail rules.

## Tests

- `tests/test_twin_modes_js.py`: in the 16-combination sweep, the lamp marker is
  visible in every combination (it now asserts the reverse).
- `tests/test_twin_security_js.py`: the light marker stays visible in Security solo.
- `tests/test_house_twin_live_rooms.py`: the "inactive security marker hides" check
  becomes "stays shown in Lights solo".
- New check: with every mode off, light, climate, energy and security markers are
  all drawn, and tapping a light still calls Home Assistant.

## Pieces

One piece: the fix above. Once it lands, every device can be tapped and controlled
whatever the mode strip shows.
