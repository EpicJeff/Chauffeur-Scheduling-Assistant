# Sounds in the twin: plan

Design: `docs/design/twin-sounds.md` (approved 2026-12-11).

## Piece 1: engine and yard

**Task 1. Contract (Claude, done).** `static/twin/sound/types.js` (`SOUND_TYPES`,
`VOICE_PARAMS`, voice contract in comments), placeholder `static/twin/sound/voices.js`
(`createVoice(ctx, type, {seed})`), `tests/test_twin_sound_contract_js.py`.

**Task 2. Engine, sources, walls, controls (Codex).**
- `static/twin/sound/sources.js` (pure, no Web Audio):
  `soundSources(plan, states, stale, weather, {seconds, low, drivers}) -> [{id, type, at:[x,y,h] lot ft | null, level?:{building, level}, indoor, t, size_ft, gust?}]`.
  Effect fixtures through `allEffectFixtures` + `createEffectDriver` (one driver per fixture id, kept in `drivers`); positions through `resolveFixture` (point = `at`, line = up to 4 emitters spaced along the path). Type map: waterfall->waterfall, sheer->sheer, fountain->fountain, deck_jet->deck_jet, spa_jet->spa_jet, bubbler->bubbler, fire->fire, steam->steam, mist->mist. `waterDrives` + `createWaterDrive` -> `pump` (at the body's polygon vertex nearest the house, ground height) and `pool_surface` (body centroid, water height), t = drive value. Fire pits (`plan.site.fire_pit`, entity state through `emission`) -> `fire` or `gas_fire` (gas fuel). Weather: `rain` t = `weather.rate` when `precip` is rain/mix/hail; `wind` t = clamp(windMps / 15), gust from the same gust the grass uses if reachable, else 0.5. t <= 0.001 sources are omitted.
- `static/twin/sound/walls.js` (pure): `wallCrossings(plan, from, to) -> number` (lot ft points with height). Counts plan walls on each storey the segment passes (building transform from `position`/`rotation`, as the generator does); a crossing inside an opening span counts 0.5; each floor/ceiling boundary between source and listener level counts 1. `isIndoor(plan, point) -> boolean` (inside a room polygon at that height). Cached by a quantised key (1 ft) per plan revision.
- `static/twin/sound/engine.js`: `createSoundEngine({tier, getPlan})` -> `{enable(), disable(), setVolume(0..1), update({states, stale, weather, listener:{position, forward, up} (three world metres), cameraDistanceFt, seconds}), stats(), dispose()}`. `enable()` must be called inside a user gesture: creates the one `AudioContext`, master gain -> `DynamicsCompressor` -> destination, one generated room impulse `ConvolverNode` (~0.6 s, exponential decay noise) on an indoor send. Per source: voice -> occlusion `BiquadFilter` (lowpass) -> gain -> `PannerNode` (HRTF on medium/high, equalpower on low; `distanceModel 'inverse'`, `refDistance` = type `ref_ft` * 0.3048, `rolloffFactor` 1) -> master; non-positional types skip the panner. Walls: gain *= 0.5^crossings, lowpass = 20000 * (600/20000)^(min(crossings,3)/3); recompute only when the listener moved > 1 ft or the plan changed. Rain gets `roof` = 1 when the listener is indoors. Voice budget 12 (8 on low) by estimated audible level; dropped sources `stop()`, rejoining sources get a new voice. Master eases down by camera distance: 1 up to 150 ft, linearly to 0.25 at 400 ft. All ramps `setTargetAtTime`, time constant 0.3 s. `visibilitychange` hidden -> `ctx.suspend()`, visible -> `resume()` when enabled. `stats()` -> `{enabled, voices, sources, mainMs}` (mainMs = last update's main-thread time).
- `static/twin/sound/prefs.js`: `chf.twin.sound` ('on'|'off', default off), `chf.twin.soundVolume` (0..1, default 0.7). `chf.twin.soundMusic` reserved for piece 2, not read yet.
- UI: `templates/house_twin.html` a `<fieldset id="twin-sound">` in `#twin-controls` with a speaker toggle button (`aria-pressed`, label "Sound") and a volume range (shown only when on); visible on wall panels too (add it to the `html[data-twin-wall]` exception). A saved 'on' does not start audio on load (browsers refuse): the button shows on, and the first pointerdown anywhere on the page calls `enable()`.
- Wiring in `static/twin/twin_view.js`: `view.sound = mountSound(view)` next to `mountWeatherSettings` (viewer only, never the editor); the render loop calls `view.sound?.update(...)` once per frame after the effects update, passing `view.live?.peek?.() || {}`, `view.live?.stale?.() ?? true`, `view.weather`, the camera and `controls.target`. Nothing is imported or allocated for Web Audio until `enable()`.
- Tests first: `tests/test_twin_sound_sources_js.py` (each source kind, drive t, stale/off omits, fire pit gas vs wood, rain and wind from weather), `tests/test_twin_sound_walls_js.py` (through a wall, through a door = 0.5, two walls, between levels, outdoors), `tests/test_twin_sound_engine_js.py` (fake AudioContext as in the contract test: nothing created before enable, budget 12/8, wall gain and lowpass values, distance ease-down, suspend on hidden, disable stops all voices, prefs load/save, no update cost when disabled), and a TestClient render of `/house` twin page asserting `#twin-sound`. Neighbours to rerun: `test_twin_sound_contract_js.py`, `test_twin_water_drive_js.py`, `test_twin_effects_js.py` if present.

**Task 3. Voices (Gemini).** Replace the placeholder in `voices.js` with real synthesis per type against the contract (water: layered filtered noise plus granular droplets, brightness and density by t and size_ft; pump: motor harmonics, pitch rising with t; fire: roar plus random crackle impulses; gas_fire: steady hiss; steam/mist: soft hiss; rain: patter bed, darker and drummier when roof = 1; wind: gusting band-passed noise). Check in Chromium with `OfflineAudioContext` renders (non-silent at t = 1, silent at t = 0, no clipping above -1 dBFS at level 1, CPU per voice), and record a short demo clip from the demo scene for the owner.

**Task 4. Check and land (Claude).** Demo shot `twin-sound` in `tools/demo_capture.py` / `tools/demo_seed.py`; measured cost (main-thread ms with sound on, voices, audio-thread where reported; draws/programs unchanged); `system_capabilities.md` entry; version bump; independent review; land piece 1.

## Piece 2: room music

**Task 5. Spike (Claude).** On the house's Music Assistant with the token: `can_group_with` for each real player against a registered twin Sendspin player; join/leave a playing speaker (Spotify and radio); sync offset and join time; sendspin-js output into a Web Audio panner. Results to the owner room by room.

**Task 6. Music listen-in (Codex).** Per the spike: hidden twin player, `POST /api/house/sound/listen` / `stop` with the lease, auth rule, list filtering, loudest-room hand-over, copy fallback if kept. Tests per the design.

## Piece 3: machines

**Task 7. Machine sources (Codex)** for mower (live position), garage door (opening/closing), fans, HVAC. **Task 8. Machine voices (Gemini).**
