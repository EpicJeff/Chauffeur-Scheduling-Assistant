# Baked tier: which baker (bake-off)

Status: DRAFT, not approved. It becomes the first step of the baked-tier proof design. It runs only after the panel readings set a go/no-go, because a no-go on the panel makes the baker choice moot.

## Question

The proof needs path traced sky, bounce and per-lamp light. Which baker makes it?

- **A. Our own baker, extended.** Today's baker rasterises a shadow cube per lamp sample and stores visibility. It has no sky and no real bounce (a room fill stands in), so A is new code: a path tracer in the bake runner's Chrome page, writing to the existing atlas.
- **B. Headless Blender Cycles** on the PC's GPU, started by the bake runner, writing to the same atlas UVs.

**Owner's rule:** choose Cycles if it gives higher quality in the same or less total time. If quality is no better and it takes longer, stay with our own.
**Not covered by the rule:** better quality but slower, or equal quality but faster. In either case the numbers go to the owner to decide.

## What is already known

| Point | Finding | Source |
|---|---|---|
| One bake per lamp in Cycles | Yes. A bake creates a single render pass, so light groups cannot split lamps in one bake. N lamps means N bakes. | Cycles `session.cpp`, `bake_setup_pass` (main branch) |
| Separate denoise step | Not always. The combined pass can be denoised during the bake; the diffuse passes are not on the denoisable list. Plan: bake combined, diffuse only, without surface colour. | Same file, and `scene/pass.cpp` |
| Blender on this PC | Not on PATH, not in the uninstall registry, not in the usual folders. | Checked 2026-12-23 |
| Libraries for A | `three-gpu-pathtracer` 0.0.31 (MIT) needs three 0.188 or later; we vendor 0.187. `oidn-web` 0.5.0 packages Intel's denoiser for the browser. Neither is vendored or tried. | Package metadata |
| Today's full bake | 9 to 14 minutes on the owner's house (2026-11-21), for lamp visibility only. | `system_capabilities.md:2765` |

The Cycles findings are from source on the main branch. Step 0 confirms them on the version we install.

## Test

Same input for both: one interior room and one exterior corner of the owner's house, exported once from the neutral bake source (geometry, `uv3` atlas UVs, texels per foot, one reflectance per chart). Two layers each: one lamp with bounce, and a uniform sky with bounce. Same bounce count, lamp shape, power and texel mask.

0. Confirm Cycles bakes the exported UVs, the denoise path and GPU use. Confirm a white-box room gives the same brightness in both bakers, to within 2%.
1. Make a long Cycles reference, without denoising. Also run A to convergence without denoising: if the two disagree beyond noise, fix the setup before comparing anything.
2. Tune neither baker on the reference views after the first scored run.

## Report

- Side-by-side pictures at **equal bake time** (two budgets: short and long), in the viewer, not only as flat textures.
- Error against the reference in linear light, and the **time to reach equal error**.
- **Total time**: export, start-up, scene build, bake, denoise, import and encode, listed separately; cold and warm runs, three each.
- **Projected full-house time** from the real layer and texel counts, with fixed and per-layer costs separate.
- **Rebake time** after one lamp moves (one layer) and after one wall moves (every layer that sees it).
- **Material mismatches**: glass, cutouts, emitters, coloured bounce, two-sided faces.
- **Seams and leaks**: chart edges, wall-to-floor joints, battens, thin trim, light through closed corners. Denoising in atlas space can smear between neighbouring charts, so each baker is shown with and without it.

Pictures of the owner's house stay on the owner's PC. Chat pictures use the demo house.

## Effort (rough, not measured)

| | Bake-off spike | Full bake path afterwards |
|---|---|---|
| A. Own baker | Path tracer, denoiser hook, atlas output. Most risk is in GPU compile time and long-running draws in the browser. | Larger: adaptive sampling, all lamp shapes, materials, resume and progress. No new dependency for anyone. |
| B. Cycles | Exporter, Blender script, importer. Most risk is in matching materials and lamp units. | Smaller renderer work, but adds install, version checks, process control, and exporter upkeep whenever geometry or materials gain a feature. |

Time box: the spike stops at 3 hours of work per baker. If one cannot produce both layers by then, that is reported as its result.

## Cost for other households

- **A** needs nothing new beyond the PC bake runner.
- **B** needs Blender on the PC that runs the bake runner, or a baking service we would have to run, pay for, and send house geometry to. A household with neither would keep today's tiers.

## Needs the owner

- Approval of this bake-off.
- For B, a yes to a portable Blender copy on the PC, outside the project and removable by deleting its folder. Nothing is downloaded before that.
