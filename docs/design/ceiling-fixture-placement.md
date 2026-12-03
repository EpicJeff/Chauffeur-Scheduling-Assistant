# Lamp fixtures on ceilings

Bug fix. Placing a lamp (or any light fixture) works on floors and walls, but a
click on a visible ceiling lands the lamp somewhere above it, in the air.

## What the code does today

The editor's click pick (`twin_view.js` `pick`) ray-casts one invisible pick
box per room. A room's box spans its floor slab up to its ceiling. The exact
ceiling mesh is only consulted after a box has won the ranking.

1. **Two boxes meet at the ceiling.** On a house with more than one level, the
   ceiling of a downstairs room sits at the underside of the upstairs floor
   slab, which is the bottom of the upstairs room's box. The ray hits both boxes
   at the same distance. When the upstairs room wins, the pick refines against
   the upstairs room's own ceiling meshes and the lamp lands on the upstairs
   ceiling, one storey up. With the upper level hidden, that is "in the air".
2. **A floor hit from below reads as that room's ceiling.**
   `library.js` `surfaceAt` turns any room hit with an upward ray into the
   ceiling *of that room*. Seen from below, a room's slab is the ceiling of the
   room underneath, not its own.
3. **Unbounded ceiling plane.** When the ray reaches a room's box but misses
   its drawn ceiling (it leaves through the side of the box, or the ceiling
   mesh is skipped), `surfaceAt` intersects the ray with the level's infinite
   ceiling plane and never checks the point against the room outline. At a
   shallow camera angle that point is far outside the house, in open air or
   above it, which is why the landing spot changes with the camera direction.
4. **Hidden roof group.** Top-floor ceilings are drawn in the roof's group. If
   the roof is hidden by the view, the exact ceiling mesh is skipped and the
   level's nominal ceiling plane is used, which is wrong under a sloped or
   vaulted ceiling.

The first job reproduces these on demo houses before changing code, and
reports which ones the views actually hit.

## The fix

- A click on a ceiling you can see places on **that** ceiling, at the drawn
  surface under the cursor, with the lamp hanging down from it.
- Room boxes that the ray hits within a small distance of each other are
  ranked by their exact drawn surfaces (ceilings and floor slabs), not by the
  box, so the nearest drawn surface wins.
- A room's floor slab seen from below resolves to the ceiling of the room
  beneath it (the room whose ceiling the slab is), never the upper room.
- A ceiling point is only accepted when it is on the drawn ceiling, or on the
  ceiling plane inside that room's outline. Anything else places nothing and
  the note says "Click a ceiling, wall or floor": a lamp never lands in the
  air, whatever the camera angle.
- A ceiling that is drawn and visible is pickable even when its parent roof
  group is hidden for the view, so sloped and vaulted ceilings keep their real
  height.
- No change to floor or wall placement, selection, or material drops, and no
  new meshes or draws: pick boxes and ceiling meshes already exist on the CPU.

## Checks

- Node tests with a two-storey and a one-storey demo house (flat and vaulted
  ceiling): a ray from inside the lower room up to its ceiling resolves to that
  room's ceiling at the drawn height; the upstairs ceiling is never chosen;
  shallow upward rays from several camera directions either land inside the
  room on its ceiling or place nothing, never outside the house.
- A browser check on a demo house: place a lamp on a ceiling in the whole-house
  view, a building focus, a level focus and a room focus. Screenshots before
  and after.
- Existing fixture, placement and selection tests stay green.
