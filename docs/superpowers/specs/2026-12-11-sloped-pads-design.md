# Sloped yard pads: design

Owner ask (hub idea `sloped-yard-pads`): set the elevation per pad point instead of flat only, with edge walls that follow the slope or step; the blend distance per point too; wall tops either follow the ground or are stepped (one level per edge: the ground at the edge's highest point plus the offset); and Live Home 3D style elevation points and lines that shape the ground under them.

## Today

A pad (`site.terraces[]`) is `{polygon, height, blend, edges[]}`. `groundAt` (JS, `static/twin/twin_ground.js`) and `ground_at` (Python, `services/twin_terrain.py`) return `height` inside the polygon and a smoothstep blend toward it within `blend` feet of its slope edges, in layer order. Walls (`twin_retaining_wall.js`) already sample the ground on both sides every foot, so a wall top already follows whatever ground it stands in. A third copy of the flat-pad maths sits in the lawn texture's fast path (`grass_lawn_texture.js`).

## Piece 1: sloped pads

What the owner can do when it lands: give each pad corner its own height and blend, see the pad surface, its slope band, lawn, grass, paths and objects follow, and choose per wall whether its top follows the ground or is stepped.

### Data (all optional; an old pad is byte-identical in every output)

- `pad.rise_ft: [number per corner]` — each corner's height above `pad.height`, -50..50, and the corner's total stays within -50..50. Absent = all zero. Relative, so the pad's Height field, "Up/Down 0.5 ft" and the move gizmo keep moving the whole pad with its slope.
- `pad.blends: [number per corner]` — blend distance at each corner, 0..50 ft. Absent = `pad.blend` at every corner. Setting the pad's Blend field writes all corners (drops `blends`).
- `wall.top: 'follow' | 'stepped'` — absent = `follow` (today's behaviour).
- Corner insert copies the interpolated rise and blend from the split edge; corner delete drops its entries (same place the editor already splices `edges`). The server refuses arrays whose length differs from the polygon.

### Surface maths (one definition, mirrored in JS and Python)

- **Inside the pad:** mean-value coordinates over the corners. Exact at every corner, exactly linear along every edge (so walls, stairs and the blend band have a well-defined edge height), smooth inside, works for concave outlines, no triangulation seams and nothing to store. A flat pad short-circuits to `height` as today.
- **Slope band outside:** each slope edge in reach contributes its edge height at its nearest point, with a band width that is the linear mix of that edge's two corner blends and a falloff `w_i = smooth(1 - d_i/width_i)`. Band weight is `max w_i`; the target is the Shepard mix `Σ u_i h_i / Σ u_i` with `u_i = (w_i / d_i)^2`, so the ground is continuous where the nearest edge switches (inner corners of L and U pads) and the target still meets the edge height at the pad boundary. Pads without per-corner arrays keep today's single-nearest-edge path byte for byte. Sharp-edge taper keeps today's rule on the nearest slope distance.
- One shared helper per language: `padSurfaceAt(pad, x, y)` and `padEdgeAt(pad, i, t) -> {height, blend}`. `groundAt`, `ground_at`, the lawn texture fast path (skipped for sloped pads), `wet_caps` bounds, the corner-drag pick plane, point snap and the stair matcher read these instead of `pad.height`.

### Walls and stairs

- **Follow:** today's wall, unchanged: bottom follows the low side, top follows the high side plus the offset, sampled every foot.
- **Stepped:** flat top over the whole edge at the highest ground along that edge (both sides sampled, same cuts) plus the offset; the bottom still follows the ground. Adjacent stepped edges at different levels meet as a step at the shared corner; the end faces close the step. To step a long run in several courses the owner adds corners.
- **Cap** follows the top in both modes (flat on stepped).
- **Stairs** stay level (real flights are): the top is the edge's highest point, the same rule as a stepped wall, and the top body fills down to the sloped pad. The card notes the fall along the edge when it exceeds one riser.

### Editor

- Clicking a pad corner selects the pad and opens that corner's row (as edge focus does for edges): **Height (ft)** as an absolute value, **Blend (ft)**, and Up/Down 0.5 ft. Pads with more than 12 corners put the rows in a collapsed **Corner heights** group, as paths do for point widths.
- Each corner label shows its height. The pad list shows a range for sloped pads ("+1 to +3 ft").
- Wall rows get **Top: Follow ground / Stepped**.
- The Grade tint already shows the slope.
- Argyle keeps using `update_pad`; it accepts the new keys. The agent tool text does not grow.

### Server

`pad_error` validates the new keys; `update_pad` and `add_pad` pass them through; `crossing_error` (fixed buildings) samples the sloped surface through `ground_at`. Copy/paste carries them.

### Cost

No new draws, materials, shaders or texture units. Mean-value interpolation is O(corners) per sample and only inside sloped pads. Measured and reported: yard build time and lawn ground-texture time on the demo yard, flat vs sloped, target under 10% more. Changing a pad's slope needs one rebake of that house, as any pad edit does today.

## Piece 2: elevation points and lines

What the owner can do when it lands: drop an elevation point or draw an elevation line anywhere on the lawn, set its height (and per point on a line) plus a blend radius, and the natural ground bends to it, with no pad or hard surface.

- `site.grade_marks[]`: `{id, kind: 'point'|'line', points: [[x,y],...], heights: [...], blends: [...]}` (a point has one entry; a line 2..50 points, heights and blends per point and interpolated along it).
- Marks shape the base ground before any pad: the ground from datum 0, then marks in order (each a smoothstep blend toward the mark's height within its blend distance of the point or line), then pads as today. So a pad still sits where it is set and slopes to the shaped ground around it.
- Same JS/Python mirror and lawn fast-path rule. Cap 60 marks per lot, refused with a message, never silently dropped.
- Editor: **Add elevation point** and **Draw elevation line** on the Ground and yard card; per-point Height and Blend rows like pad corners; drag to move; Delete. Grade tint shows them.

## Out of scope

Importing survey or contour data; cut/fill volumes; stairs that follow a slope; ground under buildings (Auto foundation already follows the highest ground).

## Tests

- JS and Python parity on a fixed grid of samples over flat, sloped convex, sloped concave and per-corner-blend pads (and marks in piece 2); a flat pad's outputs unchanged against today's values.
- Wall geometry: Follow equals today's buffers; Stepped top is flat at the expected height.
- Server: validation, length mismatch refused, corner insert/delete keeps arrays matched, round trip through reads.
- Editor: corner row edit saves the right op; insert/delete splices.
- Visual: demo shots of a sloped patio with a stepped and a follow wall, default overview, pad focus and close-up.
