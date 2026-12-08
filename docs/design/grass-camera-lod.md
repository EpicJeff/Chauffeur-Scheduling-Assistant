# Camera-centred lawn

Owner request (2026-12-07): the lawn spends blades where the camera cannot see them and too few right in front of it. Density should be a real unit with a high ceiling, blades should go properly thin, and a bad setting should be caught by the editor, not prevented by a cap.

## Today (what this replaces)

`static/twin/yard_grass.js` scatters clumps on one jittered grid over the whole lot plus a 4 ft skirt, capped by the tier's clump budget (High 200k, Max 400k clumps of 15 triangles). The budget is divided over the lot, so on a 15,000 sq ft lot the clump spacing grows past the tier's spacing everywhere, camera included: about 13 clumps (about 70 blades) per sq ft. Blades are drawn about 28 mm wide (bluegrass half width .046 ft) to close the gaps, and Scale multiplies that. Distance LOD trims a seed-sorted prefix per tile (32 tiles, full to 12 m, 15% by 60 m); clumps behind the camera only drop when their whole tile is off screen. Density (0.25 to 1) is a share of the grid. Any change to covers, seed or density rebuilds every matrix on the CPU.

## Design

### 1. Placement follows the camera, anchored to the ground

- A world-anchored lattice of clump cells, nested as power-of-two levels (a clipmap): level 0 is the finest cell, level L has cells 2^L times larger. Each level draws only its ring around the camera's ground point. Cell centres jitter by a hash of the integer cell coordinates, so a clump never moves as the camera moves, and level L's cells are a subset of level L-1's positions so rings hand over without new positions appearing.
- Density is set per area at the camera and kept per screen area further out: full density to a near radius `R0`, then clumps per sq ft fall as (R0/d)^2 and survivors widen by d/R0 to hold the cover (the same seed-threshold shrink the shader does today, so nothing pops). This keeps the triangle count roughly constant whatever the lot size or zoom, and a high orbit camera (30 m up) sees widened sparse clumps instead of the full field.
- Past the far radius there are no blades. The ground lawn material takes over with the blades' mean colour, tip lightening and patch variation, so the hand-off band shows the same colour. `R0` and the far radius come from the tier (Medium shorter, Max longer); the tier never caps near density.
- No billboards or impostors: on a cut lawn they show as stripes at grazing angles and cost overdraw. A future long-grass type can revisit cards.

### 2. GPU placement, one draw per level

- Each level is one `InstancedMesh` of the species clump. The CPU frustum-culls the ring in blocks (for example 16 x 16 cells) each frame and writes the visible block origins into an instanced attribute with a divisor of cells-per-block; the vertex shader forms the cell from the block origin and `gl_InstanceID`. A few hundred vec2 per frame; 4 to 5 draws for the whole field (today up to 32).
- What the shader needs about the ground comes from one lawn texture over the lot plus skirt (RGBA half float, about 0.25 ft per texel, capped at 2048 square):
  - R: signed distance to the nearest cover (house, porch, beds, paths, pool, pad edges, fire pits) including each cover's margin, so roots stop on exact edges with bilinear filtering instead of a stair-stepped mask;
  - G: ground height (grade and pads), replacing per-clump `groundAt`;
  - B: sky exposure (what `writeWeatherOpen` writes per instance today);
  - A: growth share, for the skirt past the lot line where blades shorten.
- One sampler added to the grass program. The owner GPU allows 16; the build measures the grass program's units and must stay within 16.
- An edit to the yard re-rasters this texture (target under 50 ms on the owner house) instead of rebuilding hundreds of thousands of matrices. Density, width, cut, fuzz and seed become uniforms: dragging them never rebuilds.
- Paver-joint grass keeps today's CPU clumps (a few thousand, exact per joint), drawn with the same material.
- Pads hidden in the editor: their footprint is drawn into the texture as a cover while hidden, so the grass on them disappears as it does today.
- Wind, seasons, rain wetness, snow, tint, colour variation and species colour keep their current shader code; only where a root comes from changes.

### 3. Controls (Lawn look card)

- **Density: blades per sq ft at the camera.** Log slider from 25 to 5,000, typed values allowed. Default about 600 (tuned on screen in the look pass). No tier ceiling. The card shows blades in view now.
- **Blade width in mm** (replaces Scale). Log slider from 0.5 to 12 mm, so most of its travel sits at the thin end. Each type sets its natural default: fine fescue 1, bermuda 2, bluegrass, ryegrass and zoysia 3, centipede 4, tall fescue 6, St. Augustine 9. Species blade shapes are rescaled so the drawn width is the stated width.
- **Grass distance** (owner, 2026-12-07): one slider with two handles on a log feet scale. Left handle: full density radius (where thinning starts, 2 to 200 ft). Right handle: blade distance (where the last blades blend into the ground, 10 to 1,000 ft). Blade distance stays at least 1.5x full density. Auto (the default) uses the quality tier's radii; moving a handle saves both. Uniforms and level meshes only, no recompile.
- Cut, fuzziness, seed, tint and colour variation stay as they are; thin, short and dense is a supported look.
- Existing plans carry over: an old density share d becomes d x 600 blades per sq ft and an old Scale s becomes s x the type's default width. The old fields still read; the card writes the new ones.

### 4. Slow-frame guard (editor)

- The editor watches frame time while it renders continuously, ignoring loading and shader warm-up. Under about 10 fps for 3 s with the tab visible, it pauses rendering and shows an in-page panel (no browser dialog) naming the biggest measured costs, for example "Lawn: 2.1M blades in view".
- Actions: lower that setting to a value estimated to reach 30 fps; resume as is; open its card. After resume it does not ask again for the same setting value.
- Editor only: the wall panel and viewer never pause.

## Pieces

1. **Camera-centred lawn and the new controls (parts 1 to 3).** You can set a thin, short, dense lawn, see full density at your feet on any lot size, and drag density and width live.
2. **Slow-frame guard (part 4).** An overloaded setting in the editor stops the slideshow and tells you what to change.

## Cost and checks

- Report draws, main-pass triangles, the grass program's texture units, its vertex instruction count and compile time, and the texture re-raster time, before and after, on the owner-house harness at High: default overview, a building focus, and a close-up at the camera's feet.
- Targets at default settings: field draws at most 5 (today up to 32); overview main-pass lawn triangles at most today's 1M budget; a yard edit no slower than today's grass rebuild.
- Look check before landing: side-by-side screenshots of those three views against today, including the far hand-off band, a dense thin short look, and the default bluegrass.
- Low tier keeps its tint-only lawn. Medium uses the same system with shorter radii. The bake is unaffected (grass is excluded from it).

## Not in this build

Long grass and seed heads, per-area lawn looks, Argyle-specific controls (Argyle's existing look op gets the new fields through the same table).
