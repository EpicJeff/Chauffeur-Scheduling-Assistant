# Camera-centred lawn: approval summary

Full design: `docs/design/grass-camera-lod.md`.

**What changes:** the lawn is placed around the camera instead of spread evenly over the lot.
- Full density at your feet on any lot size. Further out, clumps thin and widen so the cost per screen area stays flat.
- Past a tier-set distance there are no blades. The ground lawn shading takes over with the same colour, tip and patch variation.
- Blades are tied to the ground, so nothing slides as you move.
- No billboards or impostors: on cut grass they show stripes and cost overdraw.

**How it is cheap:**
- The GPU places the blades from one lawn texture (cover edges, ground height, sky exposure, skirt).
- 4 to 5 draws for the whole field instead of up to 32.
- A yard edit redraws that texture instead of rebuilding every clump.
- Density, width and cut become live sliders with no rebuild.
- One sampler added, measured to stay within the 16 units.

**Controls:**
- **Density** in blades per sq ft at the camera, 25 to 5,000. There is no tier ceiling.
- **Blade width** in mm, 0.5 to 12, with most of the slider at the thin end. Each type defaults to its real width (bluegrass 3 mm).
- Existing lawns carry over.

**Slow-frame guard (editor only):** under about 10 fps for 3 s, the editor pauses and names the costly setting. You can lower it, resume, or open its card. The wall panel and viewer never pause.

**Pieces:**
1. Camera-centred lawn and the new controls: thin, short, dense lawns at full density near you.
2. The slow-frame guard.

**Checks:** draws, triangles, texture units, shader cost and edit time, before and after, on the owner house at High. Side-by-side screenshots of the overview, a building focus and a close-up.
