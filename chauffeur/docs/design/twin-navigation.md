# Twin navigation: ground-level orbit and first-person rooms

Build 7a444b, 2026-12-10. Viewer navigation only (`static/twin/levels.js` and its callers). The editor camera (right-drag mouselook, Alt+left orbit, WASD) is unchanged.

## Why

- The viewer's orbit is clamped to 0.22-0.46 pi polar, so only about 12 degrees of sky is ever in frame. A high sun or moon is never seen.
- A swipe in a yard room jumps to a neighbour, which fights orbiting. A swipe in an inside room picks the nearest centroid in a 45-degree cone, with no regard to doors.
- Inside rooms are a top-down plan. There is no way to stand in a room and look around.

## Owner decisions (2026-12-10)

1. Yard rooms orbit only. No swipe between rooms.
2. Orbit goes down to the ground, so more sky can be seen.
3. Focusing an inside room puts you in first person at the room's centre: look 360 degrees, no free movement. Arrows point to connected rooms; tap one and the camera glides there.

That is the full list for now.

## Design

### Levels after the change

| Level | Camera | Gestures |
|---|---|---|
| House, building | Orbit, polar 0.22 pi down to the ground (below) | drag orbits, pinch/wheel zooms and commits a level change as today |
| Floor | Top-down plan, unchanged | tap a room enters it (first person) |
| Yard room | Orbit, same ground rule | drag orbits, pinch/wheel zoom; **no swipe** |
| Inside room | **First person** | drag looks; pinch/wheel changes field of view; tap an arrow moves |

The path chip (House > Building > Floor > Room) stays the way back up from every level.

### 1. Orbit down to the ground

- `orbitPolarMax` rises to the polar where the camera would meet the ground. Each frame after `controls.update()`, the camera is clamped so its height is at least `groundAt(plan, x, z) + eyeFeet` (5.33 ft). There is no fixed polar number, because terrain varies.
- **Look-up past the ground (Google Earth style).** Once the camera is held at the ground, further downward drag goes into a `tilt` angle of 0 to 70 degrees. It pitches the view up about the camera, so the target can sit above the frame top and the sky fills the view. Dragging back up first unwinds the tilt and then raises the orbit. A level change, idle, or a tap on the path chip resets the tilt to 0.
- Tilt is applied as a camera rotation after OrbitControls has placed the camera, so OrbitControls stays the only orbit controller. Device-marker projection and picking use the final camera matrix, so they stay correct.
- The orbit default pose (0.36 pi) and the level framings do not change. Only the reachable range grows.

### 2. Yard rooms: orbit only

- `swipe()` returns early for yard rooms. Drag is pure orbit.
- To get to another yard room: go up to House and tap its icon, or use an arrow. An inside room's outside door leads to the yard room beyond it, and a yard room shows arrows to building doors that open onto it (see section 3).

### 3. First person inside rooms

**Entering.** A tap on a room in the floor plan, a device fan's "go to room", or a level restore runs a 600 ms glide. It goes from the current pose to the room's eye point: the polygon centroid, or the pole of inaccessibility when the centroid falls outside an L-shaped room, at floor elevation + 5.33 ft. The view ends level, facing the room's longest open sightline (the room edge farthest from the eye point). Visibility switches to the full house (`ext`), so ceilings and other floors draw as they really are. The plan cutaway is only for the floor level.

**Looking.**
- Drag looks around: yaw is unlimited, pitch is limited to plus or minus 85 degrees, and the drag direction is not inverted (grab the world). Mouse drag on desktop works the same way.
- Pinch or wheel changes the vertical field of view from 30 to 75 degrees (default 60; the orbit stays at 38). Pinching or wheeling out past 75 degrees with the existing commit margin goes up to the floor plan, as zoom-out does today.
- The camera near plane drops to 0.05 m in first person so close walls do not clip, and is restored on exit.
- A tap on empty floor does nothing. There is no free movement (owner decision).

**Connections (what gets an arrow).** These are computed from plan data, never guessed by distance.
- **Door, slider or passage opening** on a wall whose two sides fall in two different rooms on this level. The arrow sits on the floor 2 ft inside the current room, centred on the opening, pointing through it.
- **Separator wall** (an open-plan room line, `kind: 'separator'`) shared by two rooms. The arrow sits at the midpoint of the longest shared run.
- **Stairs** (`level`, `from`, `to`, `to_level`). In the room containing the stair foot, an "up" arrow sits at the foot and leads to the room on `to_level` containing the stair head. The reverse is a "down" arrow at the head. The glide follows the stair line.
- **Exterior door** whose outside point falls in a yard room. The arrow leads to that yard room in orbit view. A yard room shows arrows back through each such door.
- A room with no connections shows no arrows. Up a level is always available. If a building's plan has no interior doors drawn, that shows up here as rooms without arrows. The fix is to draw the doors in the editor, which the editor already supports.

**Arrows.**
- One shared sprite texture, drawn like today's level icons: a chevron on a glass disc, with the target room's name as an HTML label for accessibility and keyboard use.
- Each arrow has a 52 px screen-space tap target, depth-tested so arrows behind walls do not show.
- A tap glides along a path: eye point, then the opening (or stair line), then the target eye point. The glide takes 600-900 ms by distance and is cancellable by any new drag. The view yaw turns to face the direction of travel, then settles facing into the new room.

**Devices.** Device markers for the room show exactly as they do today when a room is focused (`view.live.openRoom`). They stay tappable and keep their full controls. Nothing a person can do today is removed.

### What is removed (owner-approved 2026-12-10)

- Swipe-to-neighbour in yard rooms. It is replaced by orbit, the House icons and arrows.
- Swipe-to-neighbour in inside rooms. It is replaced by door arrows.
- The top-down inside-room view. It is replaced by first person, and the floor plan still gives the top-down look.

## Performance (owner rule: design for performance)

| Cost | Orbit to ground | First person |
|---|---|---|
| New draws | 0 | up to 1 per arrow (typically 2-6) |
| New shader programs | 0 | 0: SpriteMaterial is already compiled for the level icons |
| New texture units | 0 | 0 (one 96 px canvas texture shared by all arrows) |
| Triangles | 2 per arrow | |
| CPU per frame | 1 `groundAt` plus a clamp | arrow projection for 2-6 sprites |

- The ground-level orbit shows more sky and more of the far lawn and trees. The sky, clouds and grass LOD already handle a low camera (the editor mouselook reaches it today). The measured check is the frame time at a ground pose against the default pose on the low and high tiers, reported from `?perf=1`.
- First person draws the same scene as `ext`. The frustum holds less of it, so draws drop or stay level. This is measured at three rooms.
- Known visual risk: interior lightmaps are about 2 texels per foot, so walls seen at arm's length can look soft. This build reports what it sees; the lightmap density backlog owns the fix.

## Pieces

1. **Sky orbit and calm yard rooms.** The orbit goes down to the ground with look-up tilt, and yard rooms orbit without swipe jumps. *Once landed, you can stand in the yard, look up at a high sun or the moon, and orbit a yard room without being thrown to the next one.*
2. **First-person rooms.** First person inside rooms with door, stair and outside-door arrows and the glide between rooms. *Once landed, you can step into any room, look all round it, and walk the house door to door.*

## Tests

- `tests/test_twin_levels_js.py` (node-run, extended):
  - the polar range reaches the ground;
  - the ground clamp holds on sloped terrain;
  - tilt winds and unwinds and resets on a level change;
  - a yard room swipe is a no-op;
  - connection building: door, separator, stair up and down, exterior door to yard, no-door room has zero arrows;
  - first-person FOV clamps and zoom-out commits to the floor;
  - the glide ends at the target eye point.
- `tests/test_house_twin_levels_live.py`: devices still open for a first-person room; "go to room" from a device lands in first person.
- Look checks with Playwright on demo data:
  - the default House overview;
  - a ground pose looking up at a high sun;
  - a yard room orbit;
  - three rooms in first person, including one stair arrow.
