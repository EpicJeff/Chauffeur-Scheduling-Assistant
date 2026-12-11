# Robot mower in the twin: plan

Design: [robot-mower-twin.md](robot-mower-twin.md). Pieces land in order; piece 2 and 3
tasks get their exact briefs when piece 1 has landed.

## Contract (piece 1)

**Object kinds** (`static/twin/object_schema.json` `kinds`, same pattern as `lamp`):
- `mower`: `mower_entity` {type `lawn_mower`, default null}, `dock` {type `object_ref`,
  kind `mower_dock`, default null}, `deck_width_m` {number, default 0.40, min 0.1, max 2},
  `gps_anchor` {type `gps_anchor`, default null, read-only in the card}, `bearing_fix_deg`
  {angle, default 0, advanced}; positive is counter-clockwise in plan (the same sense
  as increasing `front_bearing_deg`).
  `gps_anchor` = `{"lat": float, "lon": float}`: the GPS reading taken while docked,
  which equals the docked mower's park point (the dock model's `park` pose).
- `mower_dock`: no extra fields.

**Ops** (`services/twin_model_ops.py`, through the existing object field op path):
- set `mower_entity` (must be `lawn_mower.*`, or null), `dock` (an existing
  `mower_dock` object id on the same site, or null), `deck_width_m`, `bearing_fix_deg`.
- `pin_mower_gps` {id, lat, lon}: sets `gps_anchor`; lat in [-90,90], lon in [-180,180].
- `clear_mower_gps` {id}.

**HA:** `lawn_mower` gets a control kind in `services/control_rules.py` (kind `other`,
same permissions as `vacuum`), so `/api/ha/card/service` accepts `lawn_mower.start_mowing`,
`pause`, `dock`. The device's position entity is the first entity on the mower's HA
device whose state has numeric `latitude` and `longitude` attributes (device_tracker
first), falling back to its first `device_tracker` while no entity has a fix,
resolved server-side in `services/twin_ha.py` as `mower_sources(model, catalogue)`
-> `{object_id: {"mower": eid, "position": eid|None, "battery": eid|None, "progress": eid|None}}`
and sent with the live layer so the client subscribes to those entities.

**Client pure module** `static/twin/live/mower_track.js` (no THREE, node-testable):
- `gpsToPlan({lat, lon}, anchor, dockAt, frontBearingDeg, bearingFixDeg) -> {x, y}` in
  plan feet (local equirectangular about the anchor; 1 m = 3.28084 ft; plan +Y = the
  twin's plan convention, documented in the test).
- `createTrack({minStepFt = 0.5, staleMs = 120000, maxGlideMs = 10000})` ->
  `{push(fix:{x,y,t}, receivedAt=t), pose(now) -> {x, y, heading, moving, stale}}`: glide between fixes
  over the measured fix gap (capped), heading from travel when a step exceeds
  `minStepFt`, eased over 400 ms, held when stopped. HA timestamps measure the fix gap;
  local receipt time starts glides and measures freshness. Only the initial fix carries
  its pre-open age, estimated as `max(0, receivedAt-t)`.
- `bearingFix(observed:{x,y}, actual:{x,y}, dockAt) -> degrees` for Fix rotation,
  counter-clockwise in plan (the same sense as increasing `front_bearing_deg`).

**Built-in models** `static/twin/live/mower_models.js`:
`builtInModel('mower'|'mower_dock') -> THREE.Group`, metres, bottom-centred, front
along -Z, one merged mesh with vertex colours on a standard lit material (1 draw).
`dockPark(record)` returns the dock model's optional `park: {at:[x,y,z], turn_deg}`
pose in metres, Y up; fallback `{at:[0,0.04,0], turn_deg:0}`. The built-in dock uses
`{at:[0,0.04,-0.20], turn_deg:180}`. Placement scale, mirrors and yaw transform the
park point; that same point is the origin for GPS placement and rotation correction.

## Contract (piece 2)

**Site shape `mow_zones`** (`services/twin_site_shapes.py` `KINDS`, same path as `yard_rooms`):
piece `{id, polygon, name, mower, area}`; closed polygon; `name` default "Mowing zone";
`mower` = id of a `mower` object on the same site or null; `area` = an area key from
that mower's adapter (string) or null. Created, edited, moved, undone and deleted through
the existing site shape ops. Deleting a mower object clears `mower` and `area` on its zones.
No new object kind; zones are not baked and cast nothing.

**Adapters** `services/mower_adapters.py` (no FastAPI, unit-testable with fakes):
- `adapter_for(mower_eid, registry) -> Adapter`: by the entity registry `platform` of
  the mower entity; `mammotion` -> Mammotion, anything else -> Generic.
- `Adapter.areas(mower_eid, states, registry, services) -> {"supported": bool,
  "reason": str|None, "areas": [{"key": str, "name": str}]}`; sorted by name.
- `Adapter.start(mower_eid, keys, states, registry, services) -> [(domain, service, data), ...]`,
  the ordered HA calls; raises `ValueError("<plain sentence>")` on an unknown key or no support.
- `Adapter.shapes(...) -> None` unless the integration exposes area polygons (none yet).
- Generic: `supported` False, reason "This mower's integration can't start by area."
- Mammotion (source confirmed 2026-12-10): `switch.py` creates area switches on the
  mower's HA device with translation key `area` or `area_plain`, unique id
  `<coordinator.unique_name>_<signed area hash>`, and state attributes `hash` and
  `order`. Entity ids can be renamed: identification uses platform + device id +
  translation key, falling back to the numeric `hash` attribute when HA's registry
  list omits translation keys. Display name is registry override `name`, then state
  `friendly_name`, then registry `original_name`. `services.yaml` and `lawn_mower.py`
  confirm `mammotion.start_mow`, targeting the mower entity, with `areas` = selected
  switch entity ids (not numeric hashes). Check HA's service list at runtime; absent
  that service, turn other area switches off, selected switches on, then call
  `lawn_mower.start_mowing`. These four sources (`switch.py`, `services.yaml`,
  `lawn_mower.py`, `const.py`) expose no entity area polygons; `shapes()` stays None.
  Source: https://github.com/mikey0000/Mammotion-HA/tree/main/custom_components/mammotion.
  No household installation was inspected.

**Endpoints** (`main.py`, beside the other `/api/house/twin` routes):
- `GET /api/house/twin/mowers/{object_id}/areas` -> the `areas()` dict plus
  `{"ha": bool}`; no HA -> `{"ha": false, "supported": false, "reason":
  "Home Assistant is not connected.", "areas": []}` with 200.
- `POST /api/house/twin/mowers/{object_id}/mow` body `{"zones": [zone_id, ...]}` ->
  every zone must exist, link this mower and have an area; runs the adapter's calls
  through `ha_api.call_service`, after `control_rules.guard(request, [mower_eid, ...targets])`.
  Returns `{"ok": true, "areas": [names]}`; refusals are 400 with a plain sentence,
  no HA 503 "Home Assistant is not connected.", HA refusal 502.
- Stop and Dock reuse `/api/ha/card/service` (`lawn_mower.pause`, `lawn_mower.dock`).

**Client** `static/twin/live/mow_zones.js` (task 5) mounts the **Mowing** mode
(`registerMode({id: 'mowing', ...})`): zone outlines + tint merged into 2 draws for all
zones, only while the mode is on; centroid labels; tap selects, shift/long-press adds;
a bar with **Mow** (calls the endpoint; disabled with the `reason` when unsupported or
a selected zone has no area), **Stop**, **Dock**. Mower marker and card stay in every mode.

## Contract (piece 3)

**Job.** A job starts when the mower entity enters `mowing` from `docked` (any other
state in between counts as part of the same job: `paused`, `returning`, `error`). It
ends at the next `docked` after it. The last finished job stays until the next starts.
Known limit: a Luba that docks mid-job to recharge and resumes starts a new job here.

**HA history** (`services/ha_api.py`):
`get_position_history(entity_id, start_iso, end_iso=None) -> [(iso, lat, lon)]`, full
attributes (position needs `latitude`/`longitude`), rows without numeric lat/lon dropped;
cached 15 s per `(entity_id, start_iso, end_iso)`; a failed read caches nothing and
returns the last good rows for that key or `None`. Mower state history uses the existing
`get_history(mower_eid, hours=24)`.

**Adapters** (`services/mower_adapters.py`): `Adapter.active_areas(mower_eid, states,
registry) -> [key] | None`. Generic: `None`. Mammotion: keys of its area switches whose
state is `on` (same identification as `areas()`).

**Endpoint** `GET /api/house/twin/mowers/{object_id}/job` (wall role, like `/areas`):
- no HA -> `{"ha": false, "job": null}` with 200; mower not linked -> `{"ha": true, "job": null}`.
- otherwise `{"ha": true, "job": null | {"start": iso, "end": iso|null, "runs": [[[t_ms, lat, lon], ...], ...], "areas": [key]|null}}`
  from the latest job in the last 24 h. `runs` are the stretches while the mower state
  was `mowing`, each thinned server-side to points at least 0.1 m apart (equirectangular
  distance); no count cap. `areas` = `active_areas()` now.
- The position entity is `mower_sources` `position` for that object (same resolution as the live layer).

**Client pure module** `static/twin/live/mow_coverage.js` (no THREE, node-testable):
- `coverageBounds(polygons, marginFt) -> {minX, minY, maxX, maxY}` (plan feet).
- `createCoverage(bounds, size = 1024) -> {size, mask: Uint8Array(size*size), paint(a:{x,y}, b:{x,y}, widthFt) -> {x0,y0,x1,y1}|null, clear(), fraction(zoneMask) -> 0..1}`:
  `paint` stamps a capsule of `widthFt` between two plan points (255 = cut), returns the
  dirty texel rect or null when outside the bounds. Texel (0,0) = (minX, minY); row = Y.
- `zoneMask(polygons, bounds, size) -> Uint8Array` (1 inside any polygon, else 0), for the
  cut fraction and for limiting the look to the chosen zones.

**Client layer** in `static/twin/live/mow_zones.js` (the Mowing mode owns coverage):
- Per mower with zones: fetch `/job` on mount, on rebuild, on a `docked -> mowing`
  transition and every 60 s while mowing; convert `runs` with `view.mowerPlanPoint(id, {lat, lon})`
  and paint segments with the mower's `deck_width_m`.
- Live: `mowers.js` dispatches `twinmowerfix` (`detail {id, x, y, t, state}`) on the
  canvas host for every accepted fix, and sets `view.mowerPlanPoint(id, gps) -> {x, y}|null`
  (same anchor, park origin, bearing as the live pose). Fixes while `state === 'mowing'`
  append a segment to the current job.
- Chosen zones: zones linked to the mower whose `area` is in `job.areas`; when `areas`
  is null or matches none, the linked zones that any painted point falls inside.
- Progress: the integration's progress sensor when the mower has one, else
  `round(100 * fraction(chosen zone mask))`. Shown as `· 63%` on the mower label while a job
  exists and in the mower card as "This job: 63% cut".
- Look: one mesh per mower over the chosen zones' triangles, its own `ShaderMaterial`
  sampling the mask (RG8 `DataTexture`: R = cut, G = travel heading; linear filter), uploaded at most twice a second.
  Cut = fresh lawn green with a stripe sheen from the heading each pass bent the grass, relative to the view; uncut = a
  slightly warmer, taller-looking tint. Draws only while the Mowing mode is on and a job
  exists. Added to `warmObjects`.
- Cost: 1 draw per mower with a job, 1 program, 1 sampler, 2 MB mask per mower (task 7; task 6 shipped R8, 1 MB); no lawn,
  ground or bake program changes.

## Contract (piece 4: cut blades)

Design: `robot-mower-cut-blades.md`. Cut grass shows on the real blades in every view.

**Site cut module** `static/twin/live/mow_cut.js` (imports only THREE and `mow_coverage.js`):
- `export const mowCutUniforms = {mowCut:{value: <1x1 RG8 zero DataTexture>}, mowCutXform:{value: Vector4(minX, minY, 1/spanX, 1/spanY)}, mowCutFade:{value: 0}}`,
  one shared object for the whole page. Plan feet; uv = (plan - xform.xy) * xform.zw; row zero = minY, flipY false.
- `createSiteCut(lotPolygon) -> {bounds, size, coverage, paint(a, b, widthFt), clear(), setFade(f), flush(now), dispose()}`:
  bounds = `coverageBounds([lot], 2)`; size = `min(1024, ceil(max(spanX, spanY) / 0.25))`, at least 2 and even;
  `coverage = createCoverage(bounds, size)` (same RG8 encoding as the coverage mask);
  on first paint it binds its own RG8 `DataTexture` (linear filter, no mips) to `mowCut` and sets `mowCutXform`;
  `flush(now)` uploads when dirty, at most every 500 ms; `clear()` zeros it; `dispose()` restores the 1x1 zero texture and fade 0.
- `cutFade(job, nowMs) -> 0..1`: no job 0; `end` null 1; else `max(0, 1 - (now - end) / 24 h)`.

**Painting** (`mow_zones.js`): every coverage `stamp` also paints the site cut with the same segment and width.
Painting already runs in every mode (`draw` -> `tickJobs`); only the overlay mesh follows the mode. When a mower's
job is reset or dropped, the site cut is cleared and every remaining job is repainted from its runs and live strokes.
`mowCutFade` = the largest `cutFade` over mowers with a job, refreshed on each tick (at least once a minute).
`stop()` disposes the site cut. Mowers need a linked zone to be tracked (unchanged).

**Blades** (`yard_grass.js`, both the field and the instanced path): uniforms merged from `mowCutUniforms`;
at the blade root (plan = `(grassRoot.x, -grassRoot.z)`) read cut with `texture` (filtered) and heading with `texelFetch`.
`c = cut * mowCutFade`: height x `mix(1, CUT_HEIGHT=0.45, c)`, lean along the pass heading (plan `(cos, sin)` -> model `(cos, -sin)`)
by `CUT_LEAN * grassShape.x^2 * c` after the clump turn, normals tilted with the lean, and a new `varying vec2 vGrassCut` (c, view sheen from the heading vs the camera direction) for a fresher tint and faint stripes.
Ground lawn, bake, sky and shadow programs unchanged. No recompile when a job starts or ends.

**Overlay**: on tiers with lawn blades the coverage mesh keeps only a faint uncut tint inside the chosen zones; Low keeps today's look.

**Cost**: +0 draws, +1 vertex sampler in the blade program, <= 2 MB texture site-wide (RG8 at 1024²); measured before/after on the demo.

## Tasks

| # | Task | Maker |
|---|------|-------|
| 1 | Mower and dock object kinds, ops, lawn_mower control kind, mower sources | codex |
| 2 | Live mower: track module, moving model, card, controls, pin and fix rotation | codex |
| 3 | Built-in low-poly mower and dock models, look check, demo shot | gemini |
| 4 | Mowing zone shape, editor drawing, area link, Mammotion adapter, Mow | codex |
| 5 | Mowing mode zone outlines and tint | gemini |
| 6 | Job path from HA history, coverage mask, progress | codex |
| 7 | Coverage look on the lawn (codex + manager browser look check; Gemini out) | codex |
| 8 | Site cut texture, always-on painting, 24 h fade | codex |
| 9 | Cut blades in the grass shader, overlay trim, look | codex |
| 10 | Live plan refresh: twin stream message, revision read, shared stream, plan watcher | codex |
| 11 | Live check (editor + two house tabs), cost, bump, capabilities | manager |

Pieces: 1 = tasks 1-3, 2 = tasks 4-5, 3 = tasks 6-7, 4 = tasks 8-9, 5 = tasks 10-11 (design: twin-live-plan-refresh.md). Each piece gets one independent
review (Claude or the other maker) before it lands.
