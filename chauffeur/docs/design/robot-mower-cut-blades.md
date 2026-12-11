# Robot mower: cut grass on the real blades (addendum, piece 4)

Adds to `robot-mower-twin.md`. Owner choice 2026-12-10: the cut shows during a job in every view, not only in Mowing mode.

## What the owner gets
While the mower works, the lawn it has cut is visibly shorter and fresher, with real mowing stripes: cut blades lean along each pass and catch the sun differently, so the stripes respond to time of day, shadows and camera angle. It shows in every view. Mowing mode keeps its zones, progress and (Low tier) the flat overlay. When the mower docks, the cut stays and fades back to normal over 24 h.

## Design
- **One site cut texture.** `static/twin/live/mow_cut.js` owns a site-wide RG8 `DataTexture` over the lawn raster's bounds (texel = max(0.25 ft, span/1024), at most 1024², at most 2 MB; the demo lot is 308², 190 KB). R = cut, G = travel heading (same encoding as the coverage mask). It is painted from the same strokes as each mower's coverage, so several mowers share it. Uploads at most twice a second. Per-mower coverage masks stay for progress.
- **Blades.** The blade vertex shader (`yard_grass.js`) samples the cut texture at the blade root, already computed for the lawn raster. Where cut: height × `CUT_HEIGHT` (0.45), the blade leans along the pass heading (`CUT_LEAN`), and a fresher-green tint goes to the fragment through the existing `vGrass` varying path (no fragment texture read). Fade: uniform `mowCutFade` (1 during a job, then linear to 0 over 24 h after the job ends). No job: a 1×1 zero texture stays bound, so there is one program and no recompile.
- **Ground lawn** (`installGroundLawnMaterial`): untouched. It promises zero samplers, and at far range blade height is not readable. Blades far-blend to it as today.
- **Low tier** (no blades): unchanged; the Mowing-mode overlay remains its cut view.
- **Mowing mode overlay** on Medium/High: drops the cut colour and sheen (the blades now carry them). It keeps a faint uncut tint inside the chosen zones so what's left stays readable.
- **Data.** Same job endpoint. A finished job still within 24 h of its end is painted at load, so a reload keeps the fading cut. Live fixes paint during a job in every mode, so the coverage layer's painting runs whether or not Mowing mode is on (only its overlay mesh depends on the mode).

## Cost
- Draws: +0. Blade program: +1 vertex sampler (16-unit budget, vertex units counted separately), about 80-140 scalar ops per blade vertex when a cut is present. At fade 0 the uniform branch skips texture reads, trig and sheen; normal mixing and lean/height multiplies still run. Ground, bake, sky and shadow programs: unchanged. Texture: ≤ 2 MB site-wide. Measured before/after on the demo (draws, programs, samplers, frame time in Exterior) and reported.

## Piece
Piece 4, "Cut grass on the lawn": usable on its own the day it lands (the real lawn shows the mower's work in every view). Tasks: 8 site cut texture + always-on painting + fade (Codex), 9 blade shader + look tuning with screenshots (Codex; manager look checks at default overview, Exterior, close-up, night).
