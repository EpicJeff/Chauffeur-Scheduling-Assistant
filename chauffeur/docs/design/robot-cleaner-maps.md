# Robot cleaners: rooms from the map, a dock per floor

Follows `robot-cleaners-twin.md`. Replaces "Rooms served" and the single-dock map anchor.

## Problem
- The robot card lists every room in the house under "Rooms it skips", above the HA link.
- The list ignores floors, same-named rooms are indistinguishable, and quick toggles revert.
- A robot that cleans two floors has one dock and one calibration.

## Design
- **Rooms come from the robot's map.** HA's robot entity holds `options.vacuum.area_mapping`
  {area_id: [segment ids]}, set by the owner in HA. A robot serves the twin rooms whose
  `ha_area` is in that mapping. No selection in Chauffeur; HA's mapping is the name mapping.
  `skip_rooms` is removed (owner-approved direction 2026-12-15); stored values are dropped on load.
- **Fallback.** No mapping (other integrations, HA offline): rooms on the dock's floor, as today.
- **Card hints.** Twin rooms on a dock's floor with no HA area, or an area the map does not
  cover, are listed once as a hint ("Not on this robot's map: Mudroom. Map it in HA.").
- **Card order.** Linked HA robot, then docks, then everything else.
- **A dock per floor.** A cleaner dock gets **Robot** (object ref). One robot, many docks.
  Each dock's map is derived: the segment ids of its floor's mapped rooms. Roomba+ segment
  ids carry the map id (`<pmap>_<rid>`, `rid_<pmap>/<rid>`); generic integrations treat
  each dock's floor as its map. Two docks on one floor: the one marked **Home** wins.
- **Calibration per dock.** `map_anchor`, `map_rotation_deg`, `map_mirror` move from the
  robot to the dock. Pin to dock, Fix position and Flip map act on the current floor's dock.
- **Home dock.** The robot's `dock` field becomes **Home dock** (default: first dock linked).
- **Which floor the robot is on.** In order: the area of `current_room` while it reports one;
  the map id of the newest `region_last_cleaned`; position fixes tagged with a map; the last
  known floor (kept across reloads); the Home dock. The card has an **It's on** floor pick to
  correct it by hand (carried and docked without a run). The robot draws, parks and shows
  its path on that floor only.
- **Migration.** Existing robot `dock` becomes the Home dock and that dock's `robot`;
  the robot's map anchor, rotation and mirror move to it. Idempotent on reload.

## Cost
No new draws, programs or samplers. Room tints stay 1 draw per level; the robot and path
draw on one floor at a time.

## No Home Assistant
Robots park at the Home dock, rooms fall back to the dock's floor, controls say HA is not
connected.

## Pieces
1. **Rooms from the map.** Served rooms from the HA mapping, skip list gone, HA link first,
   map hints on the card; migration of `dock` to Home dock.
   *Owner can:* see each robot serve exactly its mapped rooms, with no list to tick.
2. **A dock per floor.** Dock **Robot** link, per-dock calibration, floor detection,
   **It's on** pick, robot and path on the live floor.
   *Owner can:* place a dock upstairs and watch the s9 show and clean on the floor it is on.

## Checks
- First job confirms on the owner's install: `area_mapping` present for both robots, and
  which entities carry map ids (blocks piece 2 if absent; then floor = It's on + Home).
- Node tests for served rooms, dock map derivation, floor resolution order, migration.
- Screenshots: robot card before/after, two-floor robot in Cleaning mode (demo house).
