# Sloped yard pads: summary for approval

Full design: [2026-12-11-sloped-pads-design.md](2026-12-11-sloped-pads-design.md)

## Piece 1: sloped pads
Once it lands you can give each pad corner its own height and blend distance, and choose for each wall whether its top follows the ground or steps.

- **Corner heights** are stored relative to the pad's height, so the pad Height field, Up/Down and the move gizmo still move the whole pad, slope included. Corners with no height set behave as they do today.
- **Surface:** mean-value interpolation across the corners. It hits every corner exactly, runs straight along each edge, stays smooth inside, works on concave shapes, and leaves no triangle seams.
- **Blend per corner:** the slope band around the pad blends toward the pad's height at the nearest edge point. The band width changes along each edge between its two corners' values.
- **Wall top:** *Follow ground* is today's wall. *Stepped* is a flat top along the whole edge, at the edge's highest ground plus the offset. Neighbouring edges meet as a step at the shared corner. Caps follow the top.
- **Stairs** stay level and take their top from the edge's highest point. The card warns when the edge falls more than one riser along its length.
- **Editor:** click a corner to open its row, with Height, Blend and Up/Down 0.5 ft. Corner labels show their heights, and the pad list shows the height range. Wall rows get a Top choice.
- Every pad you have now looks exactly the same until you change it.

## Piece 2: elevation points and lines (as in Live Home 3D)
Once it lands you can drop an elevation point or draw an elevation line anywhere on the lawn. Each point gets a height and a blend radius, and the natural ground bends to match without needing a pad. These marks shape the base ground first, and pads then sit on top as they do now.

## Cost
No new draw calls, shaders, materials or texture units. The interpolation only runs inside sloped pads. I will measure yard build time and lawn texture time, flat against sloped, with a target of less than 10% extra. Changing a slope needs one rebake of that house, the same as any pad edit today.

## Checks
JavaScript and server give the same heights on a sample grid. Flat pads and Follow walls produce output identical to today's. Server tests cover validation and corner add and delete. Screenshots on demo data show a sloped patio with one stepped wall and one follow wall, in the overview, pad focus and close-up views.
