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
| Blender on this PC | 5.3, in the folder the owner named in the build chat. | Checked 2026-12-23; not run yet |
| Libraries for A | `three-gpu-pathtracer` 0.0.31 (MIT) needs three 0.188 or later; we vendor 0.187. `oidn-web` 0.5.0 packages Intel's denoiser for the browser. Neither is vendored or tried. | Package metadata |
| Today's full bake | The recorded 9 to 14 minutes (2026-11-21) is out of date: the owner sees 30 to 60. Now measured at 19 minutes a pass; see Baseline. | `system_capabilities.md:2765`, owner |

The Cycles findings are from source on the main branch. Step 0 confirms them on the version we install.

## Baseline: where today's bake time goes

Measured 2026-12-23 on an isolated copy of the owner's house (export of 2026-12-22), using the real runner page on the PC's GPU.

- The house has 21 atlas pages of 2048 at 8 texels per foot, and 68,735 charts. Fixtures alone give 22 lamps and 339 lamp-page renders, about 15 pages per lamp.
- The export does not say which placed devices are lamps. The timed run treats 7 of them as lamps to reach the owner's 29, so the page total is an estimate.
- The export names the owner's imported models but does not contain their files, so they were missing from the timed scene. Lamps blocked by those models would take somewhat longer to bake.

**One full pass: 19.0 minutes** (62 s to load, 1,079 s to bake) for 29 lamps, 404 lamp-page renders and 7,920 light samples.

**"Re-bake all lighting" on an out-of-date house bakes everything twice, about 38 minutes.** The runner page starts an automatic bake of stale lamps when it opens, waits for it, then runs the forced bake of every lamp. Seen in the timed run (second pass stopped at lamp 19) and confirmed in `bake_runner.js` and `bake/runtime.js`. With this, the owner's 30 to 60 minutes is plausible.

Stage shares over 677 pages, both passes:

| Stage | Share of lamp time |
|---|---|
| Encoding pages, one worker, re-encoded for every lamp | 44% |
| Waiting for idle before every sample | 19% |
| Building the bake scene again for every page | 5% |
| Readback | 4% |
| Fetching and decoding stored pages to merge into | 4% |
| Filling chart borders on the main thread | 3% |
| Rest (byte conversion, issuing draws, uploads, bookkeeping) | 21% |

Reloading pages for display after each lamp adds another 5% on top.

- The runner also keeps drawing its hidden view at Max quality throughout: 81,000 frame callbacks and 1,068 s of main-thread time in a 30-minute run. It overlaps the rows above, so the saving from stopping it has to be measured.
- Redrawing shadow maps per page is real but small: 0.7 s of GPU time in a 31 s lamp.

**Baker A is costed with these fixed:** one pass per bake, no drawing of the hidden view, scene and shadow maps reused across a lamp's pages, no idle wait on the dedicated runner, encoding in parallel workers, and each page held in memory and encoded once per run instead of once per lamp. Finished lamps must still survive an interrupted run, so resume needs its own checkpoint.

## Time target (for the owner to approve)

Proposed: **5 minutes for the full house and 30 seconds after moving one lamp**, on the owner's PC, from pressing Bake to published. This is a goal set from what feels usable, not a prediction. Path traced sky and bounce are new work whose cost the bake-off measures. A baker that cannot be projected to meet it is reported as missing the target.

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
- Approval of the time target.
