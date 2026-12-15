# Robot vacuums and mops in the house twin

Robot vacuums and mops in the twin: which rooms each robot cleaned today, tap a room to
clean it next, and the robot moving across the floor while it cleans. Generic over every
Home Assistant `vacuum` integration, with the per-brand part reduced to a small optional
adapter. First target: the owner's Roomba s9 and Braava m6 on Roomba+ (`roomba_plus`).
Reuses the robot mower's parts (docs/design/robot-mower-twin.md): object + dock, adapter
table, position anchoring, heading and glide, status card.

## What the owner gets

- A **Cleaning** twin mode: each room tinted *cleaned today*, *cleaning now* or *not yet*,
  with a label ("Kitchen · cleaned 9:42"). Legend in the corner.
- Tap a room on the floor (or in the robot's room list), tap **Clean <room> next**. Pick
  several rooms for one run. **Pause** and **Dock** beside it.
- The robot card: what it is doing and where ("Vacuuming the Family room"), rooms done
  today out of rooms it serves, battery, bin or pad/tank state when the robot reports it.
- Each robot drawn on the floor of its level, gliding along its path while it cleans,
  parked on its dock otherwise, with today's path drawn faintly behind it.

## How it stays generic

Three things are needed per robot. Each has a generic source first, and an adapter only
where the generic one is missing.

| Need | Generic source (no brand code) | Adapter (only if needed) |
|---|---|---|
| Clean a room | HA's own `vacuum.clean_area` with the twin room's linked HA area (rooms already carry `ha_area`). Offered when the entity supports it. | Brand service, e.g. a segment id call, for integrations without `clean_area`. |
| Rooms done today | Chauffeur's own record: a run it started (or saw) that finished without error marks its rooms done; with position, a room counts done once the path covered most of its floor. | Brand per-room "last cleaned" times (Roomba+ has one sensor per room). These win when present. |
| Live position | Any entity on the robot's device carrying map coordinates in its attributes (`x_mm`/`y_mm`, `vacuum_position {x,y}`, `position`), found by a small sniffing table. | Which entity and attribute, units and axis flip, when sniffing is not enough. |

A robot with none of these still shows: parked on its dock, its state, Start / Pause /
Dock, and the rooms tint from Chauffeur's own record of runs. A room with no HA area link
shows **Clean** disabled with the reason ("link this room to a Home Assistant area"),
never hidden. An area the robot does not serve says so.

Roomba+ (confirmed from its docs, checked against the owner's install in the first job):
`vacuum.clean_area` mapped to HA areas; `device_tracker.<robot>` with `x_mm`/`y_mm` pose
attributes; `sensor.<robot>_current_room`; `sensor.<robot>_last_cleaned_<room>`; mop pad
and tank sensors on the m6; bin sensors on the s9.

## Design

- **Objects.** **Robot vacuum**, **Robot mop** and **Cleaner dock** kinds in the object
  library, placed on a level like furniture, with a Model slot and a built-in low-poly
  default (disc robot, small dock). The robot links to its HA `vacuum` entity and its dock.
  Mower and cleaner share one robot code path; only defaults and the adapter table differ.
- **Rooms served.** A robot serves the rooms on its dock's level by default; its card can
  untick rooms (stairs, a rug room it should skip).
- **Map to twin.** Robot map coordinates are local metres with an unknown origin and
  rotation. The dock is the anchor (the reading while docked = the dock object), and one
  **Fix position** tap (robot stopped somewhere away from the dock, tap where it is) sets
  rotation. Until that tap, rotation is a best guess from fitting the first run's path
  inside the level's rooms, flagged "position not fixed yet". Both re-doable.
- **Motion.** As the mower: glide fix to fix over the measured gap (capped), heading from
  travel, hold when stopped, dock facing when docked, "position stale" after 2 minutes.
- **Path.** Today's path from HA history of the position entity plus live fixes, drawn as
  a faint line on the floor, cleared at midnight.
- **Mop.** The m6 is its own robot with the same card; "mopped" replaces "vacuumed" in the
  words, and pad / tank lines come from the adapter.
- **Argyle.** "Clean the kitchen" can follow on this hand path later; out of scope unless asked.

## Cost (design for performance)
- Robot and dock built-in models: 1 draw each on the existing lit program; picked models
  cost what they cost through the usual LODs.
- Room tints: all rooms of a level merged into 1 draw with vertex colour, rebuilt only when
  a room's state changes; labels use the existing label layer. Only while Cleaning is on.
- Path: 1 line draw per robot, appended in place.
- No new programs or samplers; the 16-unit budget is untouched.

## No Home Assistant
Robots, docks and the Cleaning mode still draw (robots at their docks, rooms *not yet*),
controls say "Home Assistant is not connected", nothing errors.

## Pieces
1. **Rooms and clean a room.** Robot, mop and dock objects; Cleaning mode with rooms done
   today; tap rooms and **Clean next**, Pause, Dock; card with status, battery, bin, pad.
   *Owner can:* see what the s9 and m6 did today and send either to chosen rooms from the twin.
2. **Live on the floor.** Position sniffing and the Roomba+ adapter, dock anchor and Fix
   position, glide and heading, today's path, rooms counted done from the path.
   *Owner can:* watch both robots move through the house as they clean.

Each piece adds a demo shot with invented data (demo_capture.py / demo_seed.py) and its
`system_capabilities.md` entry.
