# Twin navigation: plan

The design is in `twin-navigation.md` (approved 2026-12-10). Paths below are relative to `chauffeur/`.

## Piece 1: sky orbit and calm yard rooms

### Task 1 (Codex): orbit to the ground, look-up tilt, no yard swipe
Files: `static/twin/levels.js`, plus a per-frame hook in `static/twin/twin_view.js` if one is needed. Tests go in `tests/test_twin_levels_js.py`.
- `LEVEL_TUNING` gains `eyeFeet: 5.33`, `tiltMaxDeg: 70` and `orbitPolarCeiling: Math.PI * .95`.
- **Ground limit.** In orbit (not top) mode, `maxPolarAngle` becomes the polar where the camera height equals `groundAt(plan, cam x, cam y) + eyeFeet`. It is recomputed whenever the camera moves, and capped by `orbitPolarCeiling`. The camera is never placed below `ground + eyeFeet`, including during a zoom.
- **Tilt.** At the ground limit, drag that would push the orbit further down goes into `tilt` (radians, 0 to `tiltMaxDeg`), which pitches the camera up about its own position after OrbitControls has placed it. Reverse drag unwinds the tilt before the orbit moves. `go()`, idle and `restore()` reset the tilt to 0. Tilt is not saved.
- `swipe()` returns false for yard rooms. Inside-room swipe stays until piece 2.
- Exports for tests: `orbitGroundPolar(targetY, distance, groundY, eyeY)` (pure), plus `tilt()` and `setTilt(rad)` on the levels object.

### Task 2 (Claude, the build manager): checks and landing
- Look checks: the default overview, a ground pose looking up at a high sun, and a yard room orbit.
- Frame time at the default pose and at a ground pose, on the low tier and the high tier.
- Version bump, `system_capabilities.md` entry, land piece 1.

## Piece 2: first-person rooms

### Task 3 (Codex): room links (pure module)
New file `static/twin/room_links.js`, tested in the new `tests/test_twin_room_links_js.py`.

```
roomLinks(plan, building, roomId) -> [{to: {building, room}, kind: 'door'|'separator'|'stair-up'|'stair-down'|'outside', at: [x, y], dir: [dx, dy], level, path: [[x, y, z], ...]}]
yardLinks(plan, yardRoomId) -> same shape (outside doors back into buildings)
eyePoint(building, room) -> [x, y]   // centroid, or pole of inaccessibility if the centroid lies outside
```
- `at`, `dir` and `path` are in lot feet (world-space plan coordinates, building transform applied).
- Rules follow design section 3, "Connections".

### Task 4 (Gemini): first person and arrows in levels.js
Files: `static/twin/levels.js` and `static/twin/twin_view.js` (near plane, FOV). Tests go in `tests/test_twin_levels_js.py` and `tests/test_house_twin_levels_live.py`.
- An inside room becomes first person:
  - the camera sits at the eye point at floor elevation + `eyeFeet`;
  - drag looks: yaw is free, pitch is limited to plus or minus 85 degrees;
  - FOV runs from 30 to 75 degrees, default 60;
  - pinch-out commits up to the floor;
  - visibility is `ext`;
  - the near plane is 0.05 m and is restored on exit.
- Arrow sprites come from `roomLinks`/`yardLinks`. They are depth-tested and have HTML buttons labelled with the target room. A tap glides along `path` (600-900 ms) and is cancelled by a drag.
- Inside-room swipe and `roomNeighbour` are removed. Callers and tests are updated.
- Device markers work as today.

### Task 5 (Claude, the build manager): checks and landing
- Look checks: three rooms in first person, a stair arrow, and an outside door to the yard.
- Frame time in first person.
- Review, bump the version, and land.

## Reviews
Each implement task gets a review by a different maker: Codex work is reviewed by Gemini, and Gemini work by Codex.
