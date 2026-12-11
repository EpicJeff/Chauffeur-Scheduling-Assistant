# Robot mower in the house twin

Generic robot mower support for the twin: the mower drives across the lawn live,
you pick zones in the twin and send it mowing, and the lawn shows what is cut and
what is left. Built on Home Assistant's `lawn_mower` domain plus a small per-integration
adapter (Mammotion first). The dock, position, zone and coverage parts are written so a
robot vacuum or mop can reuse them later; vacuums are out of scope for this build.

## What the owner gets

- The mower as a model in the yard, moving while it mows, facing the way it drives,
  parked on its dock when docked. Tap it for status, battery, progress and Start / Pause / Dock.
- A **Mowing zone** object in the editor, drawn by clicking points like a pad or hardscape.
  Each zone links to one of the mower's own areas. Zones show on the lawn; select one or
  more and tap **Mow**.
- While a job runs, the chosen zones show cut lawn along the mower's path and uncut lawn
  for the rest, with the job's progress figure.

## Design

### Mower and dock (piece 1)
- **Two twin objects.** A **Robot mower** and a **Mower dock**, new object kinds in the
  object library beside cars and furniture. Both are placed, moved, turned and deleted like
  any object, and each has a **Model** slot set from the model library (import a Luba or
  any GLB, with the usual fix turn and scale). Each kind ships a built-in low-poly default
  model, so they look right before a model is picked.
- **Link.** The mower object links to its HA device on its card (same picker as other
  devices) and to its dock object. A mower with no position source sits parked on its dock
  with its controls, so any `lawn_mower` integration gets something.
- **Position.** From the mower device's `device_tracker` (or any entity on the device with
  `latitude`/`longitude`). For the Luba that is its RTK fix.
- **Anchoring GPS to the twin.** The site's lat/lon comes from the address and can be
  metres off, so the dock is the anchor: the first GPS reading while docked is pinned to
  the dock object (stored as an offset on the mower). Rotation uses the site's
  `front_bearing_deg`; an optional **Fix rotation** step (drive or carry the mower to a
  second known point, tap it in the twin) corrects any bearing error. Both are re-doable.
- **Heading.** No heading sensor, so heading is the direction of travel between fixes
  further apart than 0.15 m, eased over 0.4 s; it holds the last heading when stopped,
  and on the dock it takes the dock object's facing.
- **Motion.** Fixes arrive every few seconds. The model glides from fix to fix over the
  measured gap between fixes (capped at 10 s) rather than jumping. A fix older than 2
  minutes while the mower reports mowing shows the model greyed with "position stale".
- **Controls.** The `lawn_mower` services (`start_mowing`, `pause`, `dock`) in the device
  card and at the marker, each shown only when the entity supports it. Status, battery and
  the integration's progress sensor when it has one.

### Mowing zones (piece 2)
- **New site shape `mow_zones`**, drawn and edited with the same polygon tools as pads and
  hardscape (click points, drag handles, undo, Move to, delete). Fields: name, mower, area.
- **Area link.** The zone card lists the linked mower's areas from its adapter. If the
  integration gives no area list, the zone can still be drawn and named; **Mow** is then
  shown disabled with the reason ("this mower's integration can't start by area"), not hidden.
- **Auto zones.** If an adapter can read area shapes, the editor offers **Create zones from
  mower map**, producing ordinary editable zones. Off unless the integration provides shapes.
- **Showing zones.** A **Mowing** twin mode draws zone outlines and a light tint on the
  lawn, labels at the centroid. As with every mode, turning it off hides only the
  visualization; the mower marker and its controls always stay.
- **Start by zone.** Select one or more zones (tap, shift/long-press to add), tap **Mow**.
  The adapter selects those areas on the mower and starts it. **Stop** and **Dock** sit beside it.
- **Adapters.** A small server-side table per integration: how to list areas, how to start
  a set of areas, which progress entity to read. Mammotion is the first; its exact entities
  and services are confirmed against the owner's install in the first piece-2 job. The
  generic fallback is plain `lawn_mower.start_mowing`.
- **Argyle.** An Argyle "mow these zones" tool can follow on this hand path; it is out
  of scope here unless the owner asks.

### Mowed vs left (piece 3)
- **Path.** The current job's path comes from HA's history of the position entity since
  the job started, so opening the twin mid-job still shows everything cut so far; live
  fixes append to it.
- **Coverage.** A per-mower coverage mask (1024x1024 RG8: cut + travel heading, in the zones'
  bounding box) painted along the path with the deck width (Luba: about 0.40 m; a mower
  setting). Inside the chosen zones: cut shows as fresh lawn with moderate view-dependent
  stripe sheen (strength 0.34 scaled by the view ray's horizontal fraction, tuned on the look check),
  uncut as a slightly taller, warmer tint. The integration's progress figure shows when present;
  otherwise the cut fraction of the chosen zones' area.
- **Lifetime.** The mask clears when a new job starts; the last finished job stays until then.

### Later, not in this build
- Fresh-cut stripes on the lawn itself that fade over days (touches the lawn shader;
  its own design under the texture-unit budget).
- Robot vacuums and mops on the same dock / position / zone / coverage parts, through a vacuum adapter.
- Pushing twin-drawn zones to the mower (no integration supports it).

## Cost (design for performance)
- Mower and dock: built-in models 1 draw each on the existing lit program, no new
  samplers; a picked model costs what that model costs, through the usual model LODs.
- Zones: outlines and tints merged into 2 draws total for all zones; only while the
  Mowing mode is on.
- Coverage: 1 draw per mower over the zone bounds, its own small program with 1 sampler
  (the RG8 mask, 2 MB per mower); existing lawn and ground programs untouched, so the 16-unit budget is unaffected.
- Updates: mask painted incrementally on the CPU per fix (a few short segments), uploaded
  at most twice a second.
- Every program added is counted and warmed with the existing warm-up list.

## No Home Assistant
The mower, dock and zones still draw (mower parked at its dock), controls show
"Home Assistant is not connected", and nothing errors.

## Pieces
1. **Live mower.** Place the mower and dock objects, set their models, link the mower; the twin shows it moving while it
   mows, facing its travel, with status, battery and Start / Pause / Dock.
   *Owner can:* watch the Luba mow from the twin and send it out or home.
2. **Mowing zones.** Draw zones, link them to the mower's areas, show them in the Mowing
   mode, select and tap Mow.
   *Owner can:* start the Luba on chosen zones from the twin.
3. **Mowed vs left.** Coverage of the current job on the chosen zones, with progress.
   *Owner can:* see at a glance what is cut and what is still to do.

Each piece adds a demo shot with invented data (demo_capture.py / demo_seed.py) and its
`system_capabilities.md` entry.
