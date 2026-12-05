# Water drive: a sensor drives each body's waves and caustics

Status: proposed 2026-12-04, awaiting the owner's approval.

## What the owner gets

The pool and each spa can link a Home Assistant sensor, with an optional switch, that drives how rough
the water looks. Pump rpm 1000 to 3450 sends the pool from calm to churning; the spa's blower drives the
spa on its own. It works the same way an effect fixture's sensor works.

## Behaviour (the effect fixture rules, unchanged)

- **Switch** is optional. Linked: the switch decides. No switch but a sensor: active while the value is
  above min. Neither: always on at Level.
- **Sensor** reads the numeric state, or a named attribute (same domains as effect fixtures). **Min** and
  **max** normalise it to 0..1. Values clamp; min above max inverts.
- **Level (%)**, default 100, is used when no sensor is linked or the value is not numeric.
- **Waves at full** and **Caustics at full** (0..1, the Water look's own scale). At 0 the body shows the
  house Water look's Wave intensity and Caustics intensity. At 1 it shows the "at full" values. In between
  it blends. Switch off or unavailable, global stale, or a sensor-only link with an unavailable sensor:
  the plain Water look. With a linked switch on, an unavailable, unknown or missing sensor uses Level.
- Changes ease over about a second. **Low tier shows the still pose** at the right level.
- Wind gusts still multiply the waves on top. Flow, colour, clarity and the other look fields stay
  house-wide.

## Where it lives

- Stored as `drive` on the pool record (`plan.site.pool.drive`) and on each spa feature
  (`pool.features[i].drive`): `{entity?, sensor?, sensor_attribute?, sensor_min?, sensor_max?, strength,
  waves_max, caustics_max}`. A body without `drive` behaves exactly as today.
- Edited in Properties when the pool or a spa is selected, in a **Water drive** group: Switch, Sensor
  (entity picker, attribute list), Sensor min, Sensor max, Level, Waves at full, Caustics at full, and
  Clear. It saves through the existing pool and spa update ops. Undo works as for any shape edit.
- The server validates `drive` with the same switch and sensor rules as effect fixtures, through one
  shared helper, so the two never drift. Linked entities join the twin's existing state stream; no new
  stream.
- The drive is live only: it is outside the bake key, so linking a sensor never asks for a rebake.

## Rendering and cost

- The client reuses `effectTarget` and the effect driver's easing for each drive.
- A driven body gets its own water surface material and its own floor (caustics) material. Bodies with
  no drive keep sharing as today.
- **No new shader programs**: the clones carry the same program key.
- **No new uniform vectors**: the GPU-side look vectors become derived getters, as `waterLookWave`
  already is, so the heaviest pool program stays at 224/224.
- **No new samplers**: the 16-unit budget is untouched.
- **Draws**: at most two extra per driven body, where its materials stop merging with the pool's. I will
  measure draws, triangles and programs before and after on the demo pool and report them.

## Checks

- Tests first: server validation and op round trip (pool and spa, bad entities, min equals max, clear),
  the drive math in node (blend, switch, stale, inversion, Low snap, gust on top), and the
  material split (driven body owns its materials, undriven bodies unchanged, program count unchanged).
- Browser: the demo pool with the pool driven and the spa not, at sensor min and max, in the default
  overview, the pool focus and a close-up, day and night. I show you the before and after.
- A demo shot of the Water drive group in Properties, with invented entities.

## Pieces

One piece. A link that cannot be edited by hand, or an edit that changes nothing on screen, is not
usable alone.
