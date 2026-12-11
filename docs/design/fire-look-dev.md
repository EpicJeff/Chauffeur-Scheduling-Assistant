# Fire look-dev pass

Status: proposed, 2026-12-11. Build 746127.

## Goal

Make every fire in the twin read as fire, the way the water pass did for water:
believable flame shape and motion, a hot core that blooms, light on nearby
surfaces that flickers in step with the flame, glowing embers, and a little
smoke on wood fires. The pass covers wood fire pits, gas fire tables, porch
fireplaces (built-in firebox and model fireboxes) and `fire` effect fixtures.

Owner decision: a procedural flame first. A simulated flipbook (Mantaflow sprite
sheet) is the fallback only if the procedural result is not good enough at the
look check.

## What is there today

- One shader, `fireFlameMaterial()` in `static/twin/fire_pits.js`: additive,
  not tone mapped, 0 samplers. Wood is two crossed static cards with sine
  tongues. Gas is one card pair per tongue plus a burner glow strip or ring.
- `static/twin/effects/fire.js` reuses the wood path through string patches
  (phase, height, width, opacity). Porch fireplaces become `fire` effect
  fixtures (`effects/fireplace_fixtures.js`).
- Fire light: emitters in `live/emitters.js` (rgb 255,154,60, half output);
  `live/modes.js` sets a steady intensity. Shown either as a real light from
  the rig or as a tint on the fire's baked light channel. No flicker.
- Wood pit embers: 12 octahedra with black emissive. They never glow.
- Bloom (`static/twin/post.js`) passes only what is over 1.6 at the current
  exposure. Flame colours top out near 1.5, so the core never blooms.
- No smoke, no heat haze. No demo scene has a fire pit or an effect fire.

## Design

### 1. Look-dev scene and captures

A demo seed, `fire-lookdev`, with invented data only: one wood pit, one round
gas table, one linear gas table, a porch fireplace with the built-in firebox,
and one `fire` effect fixture line, all switched on, at night. Named captures
in `tools/demo_capture.py`:

- `twin-fire-default`: the default overview.
- `twin-fire-pit-close`, `twin-fire-gas-close`, `twin-fire-fireplace-close`,
  `twin-fire-effect-close`: close-ups.
- A short `.webm` clip of each close-up (about 4 s) so motion can be judged.

The same captures run before the change (on the build's base) and after. Each
capture also writes the cost numbers below.

### 2. Flame shape and motion

One rewritten flame shader, shared by every fire, with the fuel kind chosen by
a uniform as now. No string patching: `effects/fire.js` gets the height, width,
phase and opacity as real uniforms and attributes of the shared shader.

- **Shape:** a flame profile (wide at the base, narrowing to a tip) displaced
  by domain-warped value noise that scrolls upward faster with height. Tips
  break into separate tongues that detach and fade, instead of a fixed
  silhouette.
- **Motion:** 2 to 3 octaves of ALU value noise (no texture), scrolled upward
  at about 1.2 to 1.8 flame-heights per second, with a slow sideways sway.
  Each card or tongue has its own phase so rows never move in lockstep.
- **Colour:** a temperature value from the noise and height drives a
  blackbody-style ramp: white-yellow core, orange body, deep red tips, fading
  to nothing. Gas keeps its blue base band.
- **Cards:** wood keeps crossed cards. Cards are fit to the camera by fading a
  card whose plane faces edge-on, so the cross never shows as a thin line.
  Gas keeps one card pair per tongue.
- Target cost: under 2x the current flame fragment instruction count, 0
  samplers. If ALU noise exceeds that, one 64x64 tiling noise texture in the
  flame program only (1 sampler, outside the lit-surface budget).

### 3. Emissive and bloom response

Flames stay additive and outside tone mapping, as now. The core is driven
above the bloom threshold at the night exposure (target about 2.5 to 3x the
threshold at peak core, falling below it in the body and tips) so the core
glows and the tips do not. Daylight exposure keeps flames from blooming. No
change to the bloom pass itself.

### 4. Flickering light

One shared flicker function, `fireFlicker(t, phase)` in
`static/twin/effects/fire_flicker.js`, written once in JS and as a GLSL
string. It is the same noise as the flame's overall brightness pulse, so light
and flame move together. Range about 0.75 to 1.1 of the steady level, mostly
2 to 6 Hz with a slower swell.

- Each frame, the fire's real light (when the rig picked it) and its baked
  tint are scaled by `fireFlicker`. This runs in `draw()` after the
  selection key, so it never changes the key, never re-selects lights,
  and never triggers a bake. Bake keys stay unchanged.
- The steady level used for selection, the bake tint and the Properties
  numbers is unchanged.
- Off, stale or unavailable: no flicker (the light is off anyway).

### 5. Ember glow

- Wood pits: the existing ember pieces and the top of the log bed get an
  emissive that follows the fire switch, with a slow per-ember pulse (0.3 to
  1 Hz) from the same flicker module. The material stays one shared draw.
- Porch fireplaces and effect fires: a glowing ember strip at the base of the
  flame row, drawn inside the flame mesh (same draw), like the gas burner glow.

### 6. Smoke (wood only)

A few soft, slowly rising, alpha-blended (not additive) cards above wood
fires, dark grey, fading with height, using the same noise. All of a fire's
smoke cards are one mesh: +1 draw per wood fire while it is on, 0 when off.
Gas fires get none. Hidden on the low tier.

### 7. Heat haze: not in this pass

Haze needs a copy of the rendered scene to distort (a full-screen copy and an
extra sampler in a refraction pass), the same cost class as the transmission
pass that was removed for draw-call reasons. Left out. Its cost will be
measured and reported so the owner can decide on it later.

**Measured 2026-12-11** (owner desktop, RTX 4070 Ti SUPER through ANGLE D3D11,
1920x1080 RGBA16F, 200-frame average, CPU-timed with a readback fence):
a full-screen `copyTexSubImage2D` of the scene costs about 0.17 to 0.22 ms; the
copy plus a one-sampler noise-offset distortion pass stays in the same range
(the driver overlaps them). Desktop cost is negligible. The real cost is on
the Pi 5 panel: that copy moves about 33 MB per frame (read + write at 16 bytes
per pixel), which is several ms of its memory bandwidth, and it already runs
the low tier, where haze would be off anyway.
If built later: skip the separate copy and fold the distortion into the
existing post composite, which already samples the scene colour, offsetting
only inside screen rects around lit fires (no new draw, no lit-surface sampler,
off on the low tier).

## Cost budget and report

Reported before and after, in the look-dev scene and the default view:

- Draw calls and triangles (night, fires on).
- Flame program: fragment and vertex instruction counts, compile time.
- Samplers: lit-surface programs unchanged (16-unit budget untouched); the
  flame program 0 (at most 1).
- Frame time on the close-up and the default view.

Budget: flames and embers add 0 draws; smoke adds 1 draw per lit wood fire;
light flicker adds no light, no shadow pass and no bake work.

## Out of scope

- A simulated flipbook (only if the procedural result fails the look check).
- Heat haze (measured, not built).
- Fire on the old photographic house view (`house_hybrid_effects.js`).
- New controls. Nothing a person can do today is removed.

## Pieces

One piece. Every part above is only worth having together: a new flame with a
steady light, or flicker with the old flame, still looks off.

## Checks

- Existing fire tests stay green: `test_twin_fire_pits.py`,
  `test_twin_effect_visuals_js.py`, `test_twin_effect_driver_js.py`,
  `test_twin_effect_fixtures.py`, `test_twin_porch_fireplace_geometry_js.py`,
  `test_twin_unlit_effects_js.py`, `test_twin_post_js.py`.
- New tests: the flicker function's range and determinism; flicker never
  changes the light selection key; the shader compiles for wood and gas with
  0 samplers; smoke is absent for gas and on the low tier.
- Look check by eye in the default view and every close-up, with before and
  after pictures and clips shown to the owner.
