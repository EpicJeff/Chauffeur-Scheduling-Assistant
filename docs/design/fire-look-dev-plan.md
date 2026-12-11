# Fire look-dev pass: plan

Design: [fire-look-dev.md](fire-look-dev.md). One piece. Paths are under `chauffeur/`.

## Contract (done, by the manager)

- `static/twin/effects/fire_flicker.js`: `fireFlicker(t, phase)` in [0.75, 1.1],
  `FIRE_FLICKER_GLSL` (same function as GLSL), `firePhase(id)` in [0, 2pi).
- `tests/test_twin_fire_flicker_js.py`.

## Tasks

1. **Look-dev scene, captures and cost probe** (Codex).
   - `tools/demo_seed.py`: `fire_lookdev_demo_model()` + `seed_fire_lookdev()`: the
     porch fireplace demo plus a wood fire pit, a round gas table, a linear gas table
     (each with a demo switch entity) and one `fire` effect fixture line; demo HA
     states all `on`; night.
   - `tools/demo_capture.py`: shots `twin-fire-default`, `twin-fire-pit-close`,
     `twin-fire-gas-close`, `twin-fire-fireplace-close`, `twin-fire-effect-close`,
     each optionally also writing a ~4 s `.webm` clip, and a JSON cost sidecar:
     draw calls, triangles, program count, per flame program the translated
     vertex/fragment source line count (WEBGL_debug_shaders), active sampler
     count, link time, and median frame ms. Captures wait for settle.
   - A test for the seed (model applies, every fire type present, no real data).
2. **Before captures** (manager): run the shots on the base code, keep them in `shots/`.
3. **Flame shader, bloom response, ember strip** (Gemini).
   - Rewrite `fireFlameMaterial()` in `static/twin/fire_pits.js` per design §2-3;
     brightness pulse uses `FIRE_FLICKER_GLSL`.
   - `static/twin/effects/fire.js`: real uniforms/attributes, no string patching;
     ember strip at the flame base in the same mesh (§5).
   - Keep `test_twin_fire_pits.py`, `test_twin_effect_visuals_js.py`,
     `test_twin_unlit_effects_js.py` green; add a shader compile/sampler test.
4. **Flickering light and wood ember glow** (Codex).
   - `static/twin/live/modes.js`: scale fire real lights and fire bake tints by
     `fireFlicker(now, firePhase(id))` every frame, after the selection key; never
     change `revision`/the key; no flicker when off or stale.
   - Wood pit embers (`fire_pits.js`) glow with the pit's switch, slow pulse.
   - Tests: flicker never changes the selection key or calls the bake; off = 0.
5. **Smoke on wood fires** (Gemini). §6: one alpha-blended mesh per lit wood fire,
   none on gas, hidden on the low tier. Test for those three rules.
6. **Haze cost estimate** (manager): measure a scene-copy pass cost for the report.
7. **Review, look check, capabilities, bump, land** (manager + reviewer of the other maker).
