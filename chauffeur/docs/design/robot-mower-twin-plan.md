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

## Tasks

| # | Task | Maker |
|---|------|-------|
| 1 | Mower and dock object kinds, ops, lawn_mower control kind, mower sources | codex |
| 2 | Live mower: track module, moving model, card, controls, pin and fix rotation | codex |
| 3 | Built-in low-poly mower and dock models, look check, demo shot | gemini |
| 4 | Mowing zone shape, editor drawing, area link, Mammotion adapter, Mow | codex |
| 5 | Mowing mode zone outlines and tint | gemini |
| 6 | Job path from HA history, coverage mask, progress | codex |
| 7 | Coverage look on the lawn | gemini |

Pieces: 1 = tasks 1-3, 2 = tasks 4-5, 3 = tasks 6-7. Each piece gets one independent
review (Claude or the other maker) before it lands.
