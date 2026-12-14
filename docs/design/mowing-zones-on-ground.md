# Mowing zones follow the ground, and a grass mode icon

## The problems

1. The Mowing mode button uses the Lucide `leaf` glyph, which also means "Tree / leaf" elsewhere. It should read as grass.
2. A mowing zone's tint, outline and cut-coverage overlay are built from the zone's own corner points only. Each corner is dropped to `groundAt`, but the triangles between corners are flat. Wherever a pad, slope or grade mark changes the ground inside the zone, the overlay floats above it or sinks under it. Today you only get a clean look by snapping every corner onto pad corners.

## The fix

### Zones are draped on the ground's own lattice

The lawn is built by `terrainGeometry` (`twin_terrain_mesh.js`): a 1 ft grid (2 ft on the low tier), split at every pad edge and refined at grade marks, each vertex sampled from `groundAt`. Feeding a zone polygon into that same builder as the outline gives a surface whose vertices and creases coincide with the lawn's, so the zone sits on the real ground everywhere, whatever its corners are. That is the "projection down" the request asks for, done once at build time.

- **Tint fill:** one `terrainGeometry(plan, zonePolygon, tier, {offset})` per zone, same tier as the lawn, merged into the one existing mesh. A per-triangle zone id list keeps tap-to-select working.
- **Outline:** each edge is sampled with `groundSamples` (every foot plus every pad-edge crossing), so the line follows slopes and steps too.
- **Cut coverage overlay:** built the same way, so the coverage tint lies on the same surface as the zone.
- **Editor selection outline** for a zone (and a yard room, same code) uses the same edge sampling.
- Label positions stay at the centroid's ground height.

Corners keep their saved positions; nothing in saved plans changes. A zone drawn roughly over the lawn now looks right with no snapping.

Why not a screen-space decal: a true projected decal needs a depth pre-pass and another texture unit on a GPU already at its 16-unit budget. Draping on the lawn's own lattice gives the same exact fit at build time for no frame cost.

**Cost:** still 2 draws for zones (fill + lines) and 1 per active mower job, as now. Triangles grow from a handful per zone to about 2 per square foot (high tier) or 0.5 (low): a 4,000 sq ft zone is about 8,000 triangles, a fraction of the lawn's own. No new shaders, textures or programs. Built only when the plan changes, as now.

### Grass icon

Lucide has no grass glyph. Draw a small grass tuft (three or four blades, 24 px box, same stroke style as the rest of the strip) as our own icon beside the vendored set, and point the Mowing mode at it. The vendored Lucide file stays untouched.

## Out of scope

Changing how zones are drawn or snapped in the editor; zone data; mower behaviour.

## Pieces

One piece: both fixes land together.

## Checks

- Node tests: a zone over a sloped pad has vertices at the pad's edge crossings and every vertex at `groundAt + lift`; picking still maps triangles to the right zone; the coverage mesh follows the same surface; the mode strip asks for the grass icon.
- Look: Mowing mode in the default overview and a close-up on a demo yard with a zone crossing a sloped pad, before and after.
