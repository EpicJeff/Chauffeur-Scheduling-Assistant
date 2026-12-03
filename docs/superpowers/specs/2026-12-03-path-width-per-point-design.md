# Width per point on paths

Sidewalks, paver paths and driveways can widen or narrow along their length.

## What you can do once it lands
- Pull a side handle at any centre-line point to set that point's width. The width is the same on both sides; to bulge to one side, move the point.
- Type widths in Properties: a **Point widths** list, one row per point. A blank row uses the path's width.
- Pick **Width change: Smooth** (default, eased flare) or **Straight** (linear taper) per path.
- **Reset widths** returns every point to the path's width.
- Argyle can set the same widths through its existing path edit.

## Data
- Optional `widths` beside `points`, same length, each `null` (use `width`) or 1–30 ft. Optional `width_blend`: `smooth` | `straight`.
- A path without `widths` is exactly today's path, so existing paths and bakes are unchanged.
- Changing the path **Width** changes only unset points.
- Insert a point: it takes the width at that spot (only if the path has widths). Delete a point: its entry goes. Scale: widths scale with the path. Copy/paste keeps them.

## Geometry
- Width is a function of distance along the centre line. Each drawn point sits at its own station: a knot on smooth curves, the arc middle on rounded corners.
- Between two stations the width blends with smoothstep (Smooth) or linearly (Straight). Both stay between the two end widths, so lot and bound checks at the points stay exact.
- `path_shapes.js` gives one width-at-station helper. The boundaries offset each centre-line sample by its own half width, with mitre and bevel rules as now. Curb rings use the same edge plus 0.5 ft.
- **Pavers:** they are laid in strip space against the varying half width. Rows come from the widest point. Whole-paver mode drops stones that cross the local edge; Cut mode clips to it.
- **Python side:** the outline mirror in `twin_fixtures.py`, validation, the lot warning (each point's own radius) and the paver estimate (mean width) all follow.

## Cost
- No new draws, materials, shaders or texture units. A path without width changes keeps today's vertex count. Where a Smooth width change runs along a straight stretch, the edge gains samples at most 0.5 ft apart (capped at 64 per stretch) so the flare is visibly curved. Straight tapers need none.
- Outline cost is one extra lookup per sample.

## Not in this build
- Separate left and right widths.
- Setting widths while first drawing the path (set them after).
- Width on fences or drawn outlines.

## Tests
- JS geometry: a constant-width path is unchanged byte for byte, flare outlines are checked, smooth and rounded stations are checked, pavers respect the local edge, the curb follows the edge.
- Python: validation range and length, the outline mirror matches JS, the lot warning, the estimate.
- Editor: insert and delete keep widths in step, scale, the side-handle drag, the Properties list.
- Browser look: a driveway apron flare and a paver path narrowing, in the default overview and up close.
