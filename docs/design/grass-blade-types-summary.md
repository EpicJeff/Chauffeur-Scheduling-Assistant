# Grass blade types — approval summary

Full design: docs/design/grass-blade-types.md

**Type becomes a real blade.** The eight species from your sheet each build their own clump
geometry. Picking a type no longer overwrites your sliders.

- Kentucky bluegrass (default): today's lawn, identical, so nothing changes unless you pick.
- Perennial ryegrass: narrow, glossy, upright, 7 blades.
- Fine fescue: needles, 12 blades, floppy.
- Tall fescue: wide, coarse, stiff, 4 blades.
- Bermuda: short fine leaves lying low, 8 blades.
- Zoysia: short, stiff, dense, 8 blades.
- St. Augustine: very broad, blunt round tip, lies flat, 3 blades.
- Centipede: medium width, blunt tip, 5 blades.

Each species also gets a slight base colour (tall fescue blue-grey, centipede yellower). It is
one uniform, with no new sampler. Old saved types map to the closest species.

**Switching type** swaps one shared geometry on the existing tiles. That means no instance
rebuild and zero shader compiles.

**Full coverage at any thickness.** Scale becomes blade width only. Today it also pulls each
clump's blades together, which is why the ground shows through. Thinner blades get more blades
per clump (up to 3×), so the canopy stays closed. The tier budget becomes triangles, at today's
level. If a thin look hits that budget, the clumps spread wider and the existing "Limited by
quality budget" note says so.

**Blade counter** under Density: "Blades 1.84 M placed · 612 k drawn now · 1.1 M triangles",
live.

**Performance gate** (your house, High, default view): lawn main-pass triangles ≤ 1.0M for
every species, at normal and minimum thickness. ≤ 32 lawn draws. No new shader programs.
Species switch under 100 ms.

**Out of scope:** seed heads (grass gone to seed, a later "unmown" option), and the materials
window covering the view.

**Split:** Codex builds the engine, aliases, counter and tests. Gemini tunes each species
against your reference in Chromium. I write the contract, review, measure on your house and
show before/after.
