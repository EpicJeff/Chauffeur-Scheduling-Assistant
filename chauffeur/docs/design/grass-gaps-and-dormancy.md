# Grass: ring gaps and warm-season dormancy

Two lawn bugs, fixed together. No new draws, programs, uniforms or samplers.

## 1. Bare bands at the grass ring boundaries

**Symptom.** Looking steeply down at the yard, stepped bands with no blades show
where the blade field's distance rings meet.

**Cause.** Each ring level (`grass_field.js` `levelBlocks`) skips a block when its
farthest corner is closer than the ring's inner radius, so a finer level owns it.
The 3D distance uses `cam.lift`, the camera height above the *highest* lawn ground.
The vertex shader measures the real distance to each root, which sits at its own
ground height minus 0.04 ft. Wherever the root is lower, the real distance is
larger than the CPU estimate. The coarse level skips the block, the fine level's
ring rejects the clump (`d >= outer`), and nothing draws it. The error is
`liftTrue² − lift²`, so it grows with camera height. That is why it shows when
looking down.

**Fix.** Use two vertical offsets in `levelBlocks`:
- `lift` (smallest camera-to-root offset) for the outer reach test, as now.
- `liftMax` (largest offset: the camera against the lowest root, `groundRange.min − 0.04`,
  and the highest root when the camera sits below the ground) for the inner skip test.

`yard_grass.js` fills both from `groundRange`. Cost: a few extra blocks at the ring edges on sloped lots, whose clumps the shader
rejects. Draw calls don't change.

**Test.** `tests/test_twin_grass_field_js.py`: for a sloped ground range and a high
camera, every lattice cell the shader would accept (by its true root distance) is
in a block of the level whose ring owns it. This test fails on main.

## 2. Warm-season lawn never goes dormant

**Symptoms.** The owner's zoysia is brown in December, but the twin stays green.
Choosing a warm species didn't change the grass type, and switching the setting
to warm afterwards still didn't brown the lawn.

**Causes.**
1. The grass type (House materials › Yard, *Lawn grass type*, default cool) is not
   tied to the lawn species. Bermuda, zoysia, St. Augustine and centipede are warm.
2. With 3+ days of history, a newly selected warm lawn starts latched *green*
   (target 0). It only turns dormant after an hourly reading at or below 0 °C this
   autumn *and* a 10-day average under 12.8 °C. A mild spell, or a frost that fell
   between readings, keeps it green all winter.
3. Any change of target then moves at 1/14 per day. A settings change takes two
   weeks to show.

**Fix.**
1. Picking a species in the lawn look also saves its grass type (warm for
   bermuda, zoysia, st_augustine and centipede, cool otherwise) and updates the
   select. The select stays as a manual override.
2. Warm rule with history: a 10-day average above 18.3 °C means green. Below
   12.8 °C with a frost this cycle, *or* below 10 °C on its own, means dormant.
   Between those, the lawn keeps its last warm state. With no last warm state, it
   uses the latitude calendar (Oct–Apr at 35–50° N), not "green".
3. The season record stores the grass type. When the type changes (or an old
   record has none), dormancy jumps straight to the new target. The two-week pace
   is kept only for weather-driven change.

**Tests.** `tests/test_twin_weather_state.py`: a switch from cool to warm in
December with a mild, frost-free history → dormant at once. A 10-day average
below 10 °C with no frost → dormant. Above 18.3 °C → green, paced. In between with
no warm history → the calendar. A type change jumps; a weather change is paced.
For the species choice, a test that picking zoysia sends `lawn_grass_type: warm`.

## Checks

- Chromium: a steep top-down view of a sloped demo lawn, plus the default overview
  and a close-up, before and after. Blade counts and draws before and after.
- The warm lawn in winter preview and with a live dormant state, next to green.

## Pieces

One piece: both fixes land together.
