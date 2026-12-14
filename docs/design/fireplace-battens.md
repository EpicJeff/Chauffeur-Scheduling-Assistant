# Porch fireplace battens

Bug: a porch fireplace whose Outside (or Upper) slot is board and batten draws as smooth boards with no battens.

## Cause

Battens are not in the texture. Walls build them as real geometry: a 0.14 ft wide, 0.09 ft proud strip every foot, clipped around openings and under the roof line (`twin_generator.js`, the wall batten loop). The fireplace builds its Outside and Upper faces as plain boxes and prisms, so it only gets the board texture.

## Fix

When the resolved material asset of the fireplace's **Outside** or **Upper** slot is `board_and_batten`, add battens to that slot's faces:

- Same profile and pitch as walls: 0.14 ft wide, 0.09 ft proud, 1 ft centres, first at 0.5 ft from the face's left edge.
- Faces: every vertical face routed to that slot (the back face; on a bump-out, the two sides as well; Upper's porch-facing face above the surround).
- Each batten runs from the face's bottom to its top at that position, following a sloped top under a shed or roof cell, the way wall battens follow the roof line. A batten never crosses the firebox opening, mantel or hearth.
- Battens merge into the slot's existing mesh: **no new draws, no new materials, no new texture units**. Cost is a few dozen triangles per face.
- Bake: battens are receivers, so houses with a porch fireplace rebake once (a fireplace-only stamp in the bake key, not a global one). Lightmap proxies already handle thin batten faces.

Other slot materials are unchanged. Walls are unchanged.

## Checks

- Geometry test: a fireplace with Outside = board and batten has batten strips on the back face (and bump-out sides) at the right count and spacing; with a smooth siding, none.
- Bake key test: the fireplace stamp moves; a house without a fireplace keeps its key.
- Look: screenshots of an inset and a bump-out fireplace with board and batten, from the default overview and a close-up, before and after.

One piece; it lands as a single change.
