# Fire look-dev pass: approval summary

Full design: [fire-look-dev.md](fire-look-dev.md). One piece.

**Covers:** wood fire pits, gas fire tables (round and linear), porch fireplaces
(built-in and model fireboxes) and `fire` effect fixtures.

1. **Look-dev scene.** Demo-only night scene with each fire type switched on. Named
   captures: default view plus four close-ups and a 4 s clip of each, taken
   before and after, each with cost numbers.
2. **Flame.** One rewritten shared shader. Domain-warped ALU value noise scrolling
   upward, tongues that detach at the tips, blackbody-style colour ramp (white-yellow
   core to red tips, blue base on gas), per-card phase, crossed cards fade when
   edge-on. No more string patching in the effect fire. Target: under 2x the current
   instruction count, 0 samplers (at most one 64x64 noise texture in the flame program
   only).
3. **Bloom response.** Core peaks at about 2.5 to 3x the bloom threshold at night,
   body and tips under it. Bloom pass unchanged.
4. **Flickering light.** One shared `fireFlicker` function (JS and GLSL) drives both
   the flame's brightness pulse and the fire's light, so they move together (0.75 to
   1.1 of steady, 2 to 6 Hz plus a slow swell). It scales the real light and the baked
   tint each frame without touching light selection or bakes.
5. **Embers.** Wood pit embers and log bed glow with the switch, slow per-ember pulse.
   Fireplaces and effect fires get an ember strip at the flame base, in the same draw.
6. **Smoke.** Wood fires only: soft rising alpha cards, +1 draw per lit wood fire,
   off on the low tier.
7. **Heat haze: not built.** It needs a scene copy and a refraction pass (the cost class
   of the removed transmission pass). Measured and reported for a later decision.

**Budget:** flames and embers +0 draws, smoke +1 per lit wood fire, lit-surface
samplers unchanged (16-unit budget untouched), no extra lights, shadows or bake work.

**Fallback:** if the procedural flame fails the look check, we look at a simulated
flipbook next.
