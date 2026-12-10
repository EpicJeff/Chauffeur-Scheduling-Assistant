# Twin navigation: approval summary

Full design: `chauffeur/docs/design/twin-navigation.md`. This covers the viewer only. The editor camera is unchanged.

## What changes
1. **Orbit to the ground.** The orbit can come down to 5'4" above the terrain at any point; the camera never goes underground. Keep dragging once you are at the ground and the view tilts up (Google Earth style), up to 70 degrees, so a high sun or moon fills the frame. Dragging back up undoes the tilt first.
2. **Yard rooms orbit only.** No swipe jumps. You reach another yard room from House or by an arrow.
3. **First person inside rooms.** Tapping a room in the floor plan glides you to eye height at the room's centre.
   - Drag looks all round, up to 85 degrees up or down.
   - Pinch or the scroll wheel sets the field of view from 30 to 75 degrees. Pinching out past the limit goes back to the floor plan.
   - No free movement.
4. **Arrows to connected rooms,** taken from the plan data: doors, sliders, passages, open-plan separators, stairs (up and down), and outside doors to the yard room beyond. Tapping an arrow glides you through the doorway or along the stair into the next room. A room with no doors drawn shows no arrows.
5. **Devices** show and work in first person exactly as in a focused room today.

## Removed (your call, 2026-12-10)
- Swipe between rooms, both inside and in the yard.
- The top-down single-room view. The floor plan still gives the top-down look.

## Cost
- No new shader programs and no new texture units.
- Each arrow is one sprite (2 triangles), typically 2 to 6 per room.
- Orbiting adds one terrain lookup per frame.
- Frame time at a ground pose and in three first-person rooms gets measured on the low and high tiers.

## Pieces
1. **Sky orbit and calm yard rooms:** look up at a high sun from the yard, and orbit a yard room without being thrown to the next one.
2. **First-person rooms:** step into any room, look all round it, and walk the house door to door.

## Risk
Interior lightmaps are about 2 texels per foot, so walls seen at arm's length may look soft. I will show you what it looks like. The fix belongs to the lightmap density backlog, not this build.
