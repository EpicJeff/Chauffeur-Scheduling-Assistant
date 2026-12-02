# Grass blade types, full coverage, blade counter

Build 65f99a. Fixes two hub bugs: `grass-type-should-be-different-shaped-blades` and
`grass-is-patchy-at-100-density-with-lower-thickness`, and adds a blade counter.

## The problem today

- **Type is only a preset.** `LAWN_PRESETS` (static/twin/yard_look.js) writes Cut, Scale,
  Fuzziness and Colour variation. Every type draws the same clump from `bladeGeometry()`
  (static/twin/yard_grass.js): 5 two-segment ribbons, 25 vertices, 15 triangles.
- **Patchy at low Scale.** The vertex shader does `transformed.xz *= grassLook.y`. That
  shrinks blade width *and* each blade's root offset in the clump. So the clump's footprint
  shrinks inside a grid cell that stays the same size, and the ground shows between clumps.
  Density 100% cannot fix that, because the clump count never changes.
- **No count.** Nothing says how many blades or triangles the lawn costs.

## 1. Types are turf species with their own blade

The type list becomes the eight species on the owner's reference sheet. Each species is a
blade profile that builds its own clump geometry. It is not a preset any more: picking a type
changes the blade shape and the species base colour, and leaves Cut, Scale, Fuzziness,
Density, Tint and Variation exactly as they were.

| Species (stored id) | Blade | Blades / clump | Segments | Triangles / clump |
|---|---|---|---|---|
| Kentucky bluegrass (`kentucky_bluegrass`, default) | Today's broad ribbon with a boat tip, unchanged | 5 | 2 | 15 |
| Perennial ryegrass (`perennial_ryegrass`) | Medium-narrow, glossy, sharp tip, upright | 7 | 2 | 21 |
| Fine fescue (`fine_fescue`) | Needle: rolled, very narrow, long, floppy lean | 12 | 1 + tip | 12 to 24 |
| Tall fescue (`tall_fescue`) | Wide, coarse, stiff, upright, pointed | 4 | 2 | 12 |
| Bermuda (`bermuda`) | Short fine leaves leaning low off the clump | 8 | 1 + tip | 16 |
| Zoysia (`zoysia`) | Short, stiff, dense, sharp tip | 8 | 2 | 24 |
| St. Augustine (`st_augustine`) | Very broad, blunt rounded tip, lies flat | 3 | 2 | 9 (+3 for the round tip) |
| Centipede (`centipede`) | Medium width, blunt tip, moderate lean | 5 | 2 | 15 |

Exact widths, lengths, lean and tip shape are tuned against the reference sheet in the look
pass (step 4 below). The table fixes blade counts and the triangle cost of each clump.

**Species colour.** Each species carries a small RGB multiplier: tall fescue is greyer and
bluer, centipede is yellower and fine fescue is brighter. It is one `vec3` uniform applied
before the tint. No new sampler, no recompile.

**Kentucky bluegrass is today's lawn.** Its geometry is byte-identical to today's clump, so a
house with no look set renders exactly as before.

**Old saved types keep working.** Old saved type names are read as the closest species, in the
browser and on the server: `lawn`→Kentucky bluegrass, `fine`→fine fescue,
`thick`→St. Augustine, `meadow`→perennial ryegrass, `tall`→tall fescue. The next save writes
the new name. `LAWN_PRESETS` and the server's preset helper are removed, because a type no
longer writes slider values. This removes the "type resets my sliders" behaviour, which is the
bug itself.

**Engine side.**
- `bladeGeometry(profile, bladesPerClump)` builds one shared geometry per species and blade
  count. The shader's hard-coded `grassShape.y * 5.0` goes. The geometry stores the per-blade
  angle and base lean in the `grassShape` attribute, now a `vec4`, so the shader works for any
  blade count.
- Changing species swaps `tile.geometry` on the existing tiles. The instance matrices, seeds,
  tiles and LOD stay. The program cache key stays the same, so the swap compiles zero shaders.
  The grass part key gains the species and the coverage blade count, so the yard rebuild path
  stays correct.

## 2. Full coverage at any Scale (thickness)

Scale becomes **blade width only**. The shader scales each blade across its own axis around
its own root, so the clump keeps covering its grid cell. Blade height stays with Cut.

Thinner blades need more blades to close the canopy. On save, the build picks
`blades = ceil(species blades / scale)`, capped at 3× the species count. Width × count, the
canopy cover per clump, stays at the species' own value. While dragging the slider the
preview is live through the uniform. The extra blades arrive on release, with one geometry
swap and no instance rebuild.

**Budget.** Each tier's budget becomes triangles: today's `lawnBlades × 15`, so High is 3.0M
near field before distance thinning. When more triangles per clump would exceed it, the clump
count drops and each clump spreads wider (the existing `spread` path). The existing note
"Limited by the High quality budget" says so. Distance thinning, tiles and seeds are
unchanged.

**Performance gate (owner house, High, default orbit, after shaders settle):**
- Main-pass lawn triangles ≤ 1.0M for every species at Scale 1, and at Scale 0.5 for
  Kentucky bluegrass and fine fescue, the worst cases.
- Lawn draws ≤ 32, as today.
- Zero new shader programs, and zero programs compiled on a species switch.
- Species switch and Scale release each under 100 ms on the owner house.
- Texture units: unchanged (no sampler added).

## 3. Blade counter

A line under the Lawn look card's Density row, updated twice a second while the card is open:

> **Blades** 1.84 M placed · 612 k drawn now · 1.1 M triangles

- *placed*: clumps kept after Density × blades per clump (build result).
- *drawn now*: the sum of each tile's live `count` from distance thinning × blades per clump.
- *triangles*: the drawn-now triangles. This is the cost number.
- Low tier shows "Blades draw on Medium and above" as today.

`buildGrass` returns `bladesPerClump` and `trianglesPerClump`. The view exposes
`grassStats()` beside `grassDensityBudget()`.

## Out of scope (separate builds)

- Seed heads (the ryegrass photo shows grass gone to seed). This is a later "unmown" option,
  because heads add triangles and need their own budget.
- The House materials window covering the view (`house-materials-modal-overlay-blocks-the-viewport`).

## Split

- **Codex:** species table, geometry builder, shader `grassShape` vec4, Scale-as-width,
  coverage blade count, triangle budget, aliases (JS and Python), counter, tests first.
- **Gemini:** species look pass against the reference sheet in Chromium (widths, tips, lean,
  colour), with demo data only. Screenshots: default overview, building focus, close-up.
- **Claude:** contract and tests up front, reviews, the owner-house performance measurement,
  before/after pictures.
