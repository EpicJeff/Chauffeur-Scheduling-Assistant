# Water drive: plan

Design: `docs/twin_water_drive_design.md` (approved 2026-12-04). One piece. Maker: Codex for every task
(Gemini unavailable until 2026-12-08). Review: a Claude job.

## Data contract

`drive` on `plan.site.pool` and on each spa in `pool.features` (kind `spa` only):

```
{entity?, sensor?, sensor_attribute?, sensor_min?, sensor_max?, strength, waves_max, caustics_max}
```

- `entity`: effect fixture switch domains. `sensor` + `sensor_attribute`: effect fixture sensor rules,
  `sensor_min != sensor_max` required with a sensor, forbidden without one.
- `strength` 0..1, default 1. `waves_max`, `caustics_max` 0..1, default 1.
- `drive: null` in a change removes it. An empty drive (no entity, no sensor) is allowed and is
  "always on at Level".

## Tasks

1. **Server validation and stream.** `services/twin_effect_fixtures.py`: factor the switch/sensor/
   attribute/min/max checks out of `validate` into `sensor_link(value)` and use it from both effect
   fixtures and a new `water_drive(value)`. `services/twin_site_shapes.py`: allow and validate `drive`
   on the pool (both allowed-key sets) and on spa features (`pool_feature`). `main.py` stream ids
   (beside the effect fixture line): add pool and spa drive `entity` and `sensor`.
   Tests: `tests/test_twin_water_drive.py` (new): validation cases, op round trip through the pool and
   spa update ops, clear with null, stream ids include drive entities, effect fixture behaviour
   unchanged (`tests/test_twin_effect_fixtures.py` stays green).
2. **Drive math.** `static/twin/effects/water_drive.js` (new): `waterDrives(plan)` -> `[{bodyId, drive}]`
   for pool and spas with a drive; `createWaterDrive(drive, {low})` wraps `createEffectDriver` and
   returns the eased `t`; `driveGains(look, drive, t)` -> `{waves, caustics}` gains on the look's `v/.5`
   scale, blended from the look's `waves`/`caustics` (t=0) to `waves_max`/`caustics_max` (t=1).
   Tests: `tests/test_twin_water_drive_js.py` (node): blend, switch off, stale, no sensor = Level,
   inversion, Low snaps, no HA (empty states) = plain look.
3. **Rendering.** `static/twin/effects/water_surface.js` and `underwater.js`: the GPU-side look vectors
   become derived getters (as `waterLookWave` already is) that apply a per-uniforms drive override for
   wave gain and caustic gain, gust still multiplies waves; no new uniform vectors. `twin_yard.js`:
   a driven body gets its own surface material (even with no effect sources) and its own underwater
   material keyed by body id; the pool part key includes the driven body ids only (not the values);
   `water.update` takes `states` and `stale` and updates each driven body each frame. `twin_view.js`
   passes `view.live?.peek?.()` and `view.live?.stale?.()`. The drive stays out of every bake key.
   Tests: extend `tests/test_twin_water_drive_js.py`: driven body owns its materials, undriven bodies
   share as before, program cache keys unchanged, gains reach the getters, bake key unchanged when a
   drive is added. Keep `tests/test_twin_water_surface_js.py`, `tests/test_twin_water_look_js.py`,
   `tests/test_twin_effect_lighting_water_js.py`, `tests/test_twin_pool_features_js.py` green.
4. **Properties.** `static/twin/editor/selection_fields.js`: a **Water drive** group for `pool` and
   `spa`: Switch, Sensor (entity picker and attribute datalist as in `editor/effects.js`), Sensor min,
   Sensor max, Level (%), Waves at full, Caustics at full, Clear water drive. Saves through
   `shapeOperation`. Tests: `tests/test_twin_water_drive_editor_js.py` (new).
5. **Demo shot.** `tools/demo_capture.py` + `tools/demo_seed.py`: shot `twin-water-drive`, the demo pool
   selected in the editor with the Water drive group filled with invented entities.

Version bump and `system_capabilities.md` entry: the manager, before the final review.
